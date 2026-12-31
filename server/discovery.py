"""UDP discovery and presence. The chat server runs a Responder in a thread.

R1 runs this file alone for LAN-B, because broadcasts stop at the router:
python3 -m server.discovery CONFIG
"""
import argparse
import ipaddress
import socket
import threading

from shared.protocol import ProtocolError, decode_message, encode_message
from shared.tls import load_config


class Responder:
    """Answer DISCOVER with the server's endpoint and HEARTBEAT with the online users.

    online(session_id, address) returns usernames, or None for an unknown session.
    R1 has no sessions, so it leaves online unset and ignores heartbeats.
    """

    def __init__(self, cfg, tcp_port, online=None):
        self.address = cfg["server_address"]
        self.tcp_port = tcp_port
        self.online = online
        self.network = ipaddress.ip_network(cfg.get("discovery_network", "0.0.0.0/0"))
        self.stopping = threading.Event()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # On Linux a socket bound to one LAN address does not receive broadcasts.
        listen_on = "127.0.0.1" if self.address.startswith("127.") else ""
        self.sock.bind((listen_on, cfg["udp_port"]))
        self.sock.settimeout(0.5)  # lets run() notice stopping
        self.udp_port = self.sock.getsockname()[1]

    def reply(self, data, address):
        """Return the answer to one datagram, or None to stay silent."""
        try:
            msg = decode_message(data, sender="client", transport="udp")
        except ProtocolError:
            return None
        if msg["type"] == "HEARTBEAT":
            users = self.online(msg["session_id"], address) if self.online else None
            return None if users is None else dict(type="ONLINE_LIST", users=users)
        if ipaddress.ip_address(address) not in self.network:
            return None
        return dict(type="ANNOUNCE", nonce=msg["nonce"], server_address=self.address,
                    tcp_port=self.tcp_port, udp_port=self.udp_port)

    def run(self):
        while not self.stopping.is_set():
            try:
                data, source = self.sock.recvfrom(2048)
                answer = self.reply(data, source[0])
                if answer:
                    self.sock.sendto(encode_message(answer, sender="server", transport="udp"), source)
            except TimeoutError:
                continue
            except OSError:  # Windows reports a client's closed port on the next receive.
                self.stopping.wait(0.01)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("config")
    cfg = load_config(parser.parse_args().config)
    responder = Responder(cfg, cfg["tcp_port"])
    print("Discovery", *responder.sock.getsockname(), flush=True)
    try:
        responder.run()
    except KeyboardInterrupt:
        print("Stopped")


if __name__ == "__main__":
    main()
