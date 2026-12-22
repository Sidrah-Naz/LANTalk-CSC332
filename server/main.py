"""Threaded TLS endpoint. Run with python -m server.main CONFIG."""
import argparse
from contextlib import closing
import logging
import secrets
import signal
import socket
import socketserver
import sqlite3
import threading

from shared.protocol import ProtocolError, ping_reply, receive_message, send_message
from shared.tls import load_config, server_context
from . import accounts, chat


class Server(socketserver.ThreadingTCPServer):
    request_queue_size = 64

    def __init__(self, cfg):
        self.context = server_context(cfg)
        self.database = cfg["database"]
        accounts.initialize(self.database)
        self.lock = threading.Lock()
        self.sessions = {}
        self.connections = set()
        super().__init__((cfg.get("bind_address", cfg["server_address"]), cfg["tcp_port"]), Handler)

    def get_request(self):
        raw, address = super().get_request()
        # Only the worker waits for handshake bytes.
        return self.context.wrap_socket(raw, server_side=True,
                                        do_handshake_on_connect=False), address

    def process_request(self, request, address):
        with self.lock:
            if len(self.connections) >= 64:
                request.close()
                return
            self.connections.add(request)
        try:
            super().process_request(request, address)
        except RuntimeError:
            with self.lock:
                self.connections.discard(request)
            raise

    def shutdown_request(self, request):
        with self.lock:
            self.connections.discard(request)
        super().shutdown_request(request)

    def server_close(self):
        with self.lock:
            active = list(self.connections)
        for conn in active:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        super().server_close()  # Joins non-daemon workers.


class Handler(socketserver.BaseRequestHandler):
    def send(self, message):
        with self.send_lock:
            send_message(self.request, message, sender="server")

    def error(self, code, detail):
        self.send(dict(type="ERROR", code=code, detail=detail))

    def handle(self):
        self.send_lock = threading.Lock()
        self.username = None
        try:
            self.request.settimeout(10)
            self.request.do_handshake()
            self.request.settimeout(60)
            with closing(accounts.connect(self.server.database)) as db:
                self.run_session(db)
        except (EOFError, OSError):
            logging.debug("Peer disconnected or TLS failed")
        except sqlite3.Error:
            logging.error("Database operation failed, closing connection")
        finally:
            if self.username:
                with self.server.lock:
                    del self.server.sessions[self.username]
                    logging.info("Session closed, active=%d", len(self.server.sessions))

    def run_session(self, db):
        failures = 0
        while True:
            try:
                msg = receive_message(self.request, sender="client")
            except ProtocolError as exc:
                logging.warning("Rejected frame, code=%d", exc.code)
                self.error(exc.code, str(exc))
                return
            kind = msg["type"]
            if kind == "ERROR":
                return
            if self.username:
                if kind == "LOGOUT":
                    return
                if kind == "PING":
                    self.send(ping_reply(msg))
                elif kind in ("MSG", "GROUP_JOIN", "HISTORY", "DELIVERED"):
                    try:
                        self.chat_request(db, msg)
                    except ProtocolError as exc:
                        self.error(exc.code, str(exc))
                elif kind != "PONG":
                    self.error(403, "Operation unavailable")
                continue
            if kind not in ("REGISTER", "LOGIN"):
                self.error(401, "Login required")
                continue
            success = self.account_request(db, kind, msg["username"], msg["password"])
            del msg
            if success:
                continue
            failures += 1
            if failures >= 5:
                return

    def route(self, user, event):
        with self.server.lock:
            peer = self.server.sessions.get(user)
        if peer:
            try:
                peer.send(event)
            except OSError:
                logging.info("Peer disconnected during routing")

    def chat_request(self, db, msg):
        kind = msg["type"]
        if kind == "GROUP_JOIN":
            self.send(chat.join(db, self.username, msg["group_id"]))
        elif kind == "HISTORY":
            for item in chat.history(db, self.username, msg):
                self.send(item)
        elif kind == "DELIVERED":
            author = chat.delivered(db, self.username, msg)
            if author:
                self.route(author, dict(msg, recipient=self.username))
        else:
            ack, event, peers = chat.store(db, self.username, msg)
            try:
                self.send(ack)
            finally:
                for peer in peers:
                    self.route(peer, event)

    def account_request(self, db, kind, user, password):
        if not accounts.valid_credentials(user, password):
            self.error(400, "Invalid account format")
        elif kind == "REGISTER":
            if accounts.register(db, user, password):
                self.send({"type": "REGISTER_OK"})
                return True
            self.error(403, "Username unavailable")
        elif accounts.authenticate(db, user, password):
            # A concurrent peer must never send before LOGIN_OK.
            with self.send_lock:
                with self.server.lock:
                    if user not in self.server.sessions:
                        self.username = user
                        self.session_id = secrets.token_urlsafe(32)
                        self.server.sessions[user] = self
                        logging.info("Login accepted, active=%d", len(self.server.sessions))
                if self.username:
                    self.request.settimeout(300)
                    send_message(self.request, dict(type="LOGIN_OK", session_id=self.session_id),
                                     sender="server")
                    return True
            self.error(403, "Already signed in")
        else:
            self.error(401, "Invalid credentials")
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("config")
    cfg = load_config(parser.parse_args().config)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    with Server(cfg) as server:
        server.timeout = 0.25
        print("Listening", *server.server_address, flush=True)
        while not stop.is_set():
            server.handle_request()
    logging.info("Server stopped")


if __name__ == "__main__":
    main()
