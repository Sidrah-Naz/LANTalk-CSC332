"""One receiver per client. Other threads may submit complete frames."""
import secrets
import socket
import threading
import time

from shared.avatar import encode_avatar
from shared.fairlock import FairLock
from shared.protocol import TYPING_SECONDS, ProtocolError, receive_message, send_message
from shared.tls import connect_tls


class Client:
    def __init__(self, config, inbox=None):
        self.inbox = {} if inbox is None else inbox
        self.indicators = {}
        self.state_lock = threading.Lock()
        self.probe = None
        self.last_rtt_ms = None
        self.sock = connect_tls(config)
        self.lock = FairLock()
        self.username = self.session_id = None

    def send(self, kind, **fields):
        try:
            with self.lock:
                send_message(self.sock, dict(type=kind, **fields), sender="client")
        except OSError:
            self.close()
            raise

    def receive(self):
        try:
            event = receive_message(self.sock, sender="server")
        except (OSError, EOFError, ProtocolError):
            self.close()
            raise
        kind = event["type"]
        if kind == "TYPING":
            cid = event["conversation_id"]
            with self.state_lock:
                if event["active"]:
                    self.indicators[cid] = time.monotonic() + TYPING_SECONDS
                else:
                    self.indicators.pop(cid, None)
        elif kind == "PING" and self.username:
            self.send("PONG", nonce=event["nonce"])
        elif kind == "PONG":
            with self.state_lock:
                if self.probe and self.probe[0] == event["nonce"]:
                    self.last_rtt_ms = (time.monotonic() - self.probe_started) * 1000
                    self.probe[1].cancel()
                    self.probe = None
        return event

    def ping(self, timeout=10):
        """Call with a running receiver. A missed reply interrupts blocked reads."""
        if not self.username or timeout <= 0:
            raise ValueError("Authenticated session and positive timeout required")
        nonce = secrets.token_hex(16)
        timer = threading.Timer(timeout, self._expire, args=(nonce,))
        timer.daemon = True
        with self.state_lock:
            if self.probe:
                raise RuntimeError("Probe already outstanding")
            self.probe_started = time.monotonic()
            self.probe = nonce, timer
            timer.start()
        self.send("PING", nonce=nonce)
        return nonce

    def _expire(self, nonce):
        with self.state_lock:
            if self.probe and self.probe[0] == nonce:
                self._close_locked()

    def typing(self, conversation, active):
        self.send("TYPING", conversation_id=conversation, active=active)

    def is_typing(self, conversation):
        with self.state_lock:
            if self.indicators.get(conversation, 0) > time.monotonic():
                return True
            self.indicators.pop(conversation, None)
            return False

    def accept(self, event):
        """Merge before acknowledging. Return True only for a new display row."""
        if event["type"] != "MSG" or not self.username:
            raise ValueError("Expected a signed-in message")
        key = (self.username, event["conversation_id"], event["message_id"])
        fresh = key not in self.inbox
        self.inbox.setdefault(key, event.copy())
        if event["source"] != "history":
            self.delivered(event)
        return fresh

    def read(self, event):
        self.send("READ", conversation_id=event["conversation_id"],
                  message_id=event["message_id"])

    def register(self, username, password):
        if self.username:
            raise RuntimeError("Already logged in")
        self.send("REGISTER", username=username, password=password)
        return self.receive()

    def login(self, username, password):
        if self.username:
            raise RuntimeError("Already logged in")
        self.send("LOGIN", username=username, password=password)
        reply = self.receive()
        if reply["type"] == "LOGIN_OK":
            self.username = username
            self.session_id = reply["session_id"]
            self.sock.settimeout(310)
        return reply

    def private_id(self, recipient):
        if not self.username:
            raise RuntimeError("Login required")
        return "p:" + ":".join(sorted([self.username, recipient]))

    def set_avatar(self, image):
        """Upload bounded PNG bytes, or None to clear. Receive AVATAR asynchronously."""
        if not self.username:
            raise RuntimeError("Login required")
        self.send("SET_AVATAR", avatar=encode_avatar(image))

    def get_avatar(self, username):
        """Fetch latest profile image; the receiver handles the AVATAR response."""
        if not self.username:
            raise RuntimeError("Login required")
        self.send("GET_AVATAR", username=username)

    def join(self, group):
        self.send("GROUP_JOIN", group_id=group)

    def message(self, conversation, text, message_id=None):
        if message_id is None:
            message_id = secrets.token_hex(16)
        self.send("MSG", conversation_id=conversation, text=text, message_id=message_id)
        return message_id

    def history(self, conversation, before_id=None):
        cursor = {} if before_id is None else {"before_id": before_id}
        self.send("HISTORY", conversation_id=conversation, **cursor)

    def delivered(self, event):
        if event["type"] != "MSG" or event["source"] == "history":
            raise ValueError("Only acknowledge received messages")
        self.send("DELIVERED", conversation_id=event["conversation_id"],
                  message_id=event["message_id"])

    def logout(self):
        try:
            self.send("LOGOUT")
        finally:
            self.close()

    def close(self):
        with self.state_lock:
            self._close_locked()

    def _close_locked(self):
        self.indicators.clear()
        if self.probe:
            self.probe[1].cancel()
            self.probe = None
        self.username = self.session_id = None
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()
