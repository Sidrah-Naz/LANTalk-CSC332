"""One receiver per client. Other threads may submit complete frames."""
import secrets
import socket
import threading

from shared.protocol import receive_message, send_message
from shared.tls import connect_tls


class Client:
    def __init__(self, config):
        self.sock = connect_tls(config)
        self.lock = threading.Lock()
        self.username = self.session_id = None

    def send(self, kind, **fields):
        with self.lock:
            send_message(self.sock, dict(type=kind, **fields), sender="client")

    def receive(self):
        return receive_message(self.sock, sender="server")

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
        self.username = self.session_id = None
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()
