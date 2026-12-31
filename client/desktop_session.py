"""One pair of queues per sign-in attempt. Workers never touch Tk."""
import queue
import ssl
import threading

from client import presence
from client.network import Client
from client.transfers import Transfers
from shared.protocol import ProtocolError


class Session:
    def __init__(self, config, username, password, register):
        self.events = queue.Queue()
        self.commands = queue.Queue()
        self.stopped = threading.Event()
        self.client = self.transfers = None
        self._credentials = [username, password]
        threading.Thread(target=self.run, args=(config, register),
                         daemon=True).start()

    def submit(self, method, *args):
        self.commands.put((method, args))

    def notify(self, detail):
        self.events.put(dict(type="DISCONNECTED", detail=detail))

    def run(self, config, register):
        try:
            client = self.client = Client(config)
            if self.stopped.is_set():
                return
            action = client.register if register else client.login
            result = action(*self._credentials)
            self._credentials.clear()
            if result["type"] == "LOGIN_OK":
                result["tls"] = client.sock.version()
                result["peer"] = client.sock.getpeername()[:2]
                self.transfers = Transfers(client, config.get("downloads"))
            self.events.put(result)
            if result["type"] != "LOGIN_OK":
                return
            # Start after LOGIN_OK is queued, since the window needs its contact list first.
            # Use the verified TLS peer, never an address taken from UDP.
            threading.Thread(target=presence.run, daemon=True, args=(
                (result["peer"][0], config["udp_port"]), result["session_id"],
                self.events.put, self.stopped)).start()
            threading.Thread(target=self.listen, daemon=True).start()
            while True:
                method, args = self.commands.get()
                if method == "stop":
                    if client.username:
                        client.logout()
                    return
                try:
                    getattr(client, method)(*args)
                except (ProtocolError, ValueError) as exc:
                    self.events.put(dict(type="ERROR", detail=str(exc)))
        except ssl.SSLCertVerificationError:
            self.notify("Certificate rejected. Check the trusted CA and server name.")
        except (OSError, EOFError, ValueError, RuntimeError):
            self.notify("Connection failed or closed. Check the server and TLS settings.")
        finally:
            self._credentials.clear()
            if self.client:
                self.client.close()

    def listen(self):
        try:
            while not self.stopped.is_set():
                event = self.client.receive()
                if event["type"] == "MSG":
                    self.client.accept(event)
                if "transfer_id" in event:
                    self.transfers.handle(event)
                else:
                    self.events.put(event)
        except (OSError, EOFError, ValueError):
            self.notify("Connection closed. Sign in again to reconnect.")
            self.stop()

    def stop(self):
        self.stopped.set()
        if self.transfers:
            self.transfers.close()
        self.submit("stop")
