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
import time

from shared.avatar import decode_avatar, encode_avatar
from shared.fairlock import FairLock
from shared.protocol import ProtocolError, ping_reply, receive_message, send_message
from shared.tls import limit_buffers, load_config, server_context
from . import accounts, chat
from .discovery import Responder
from .files import FileRelay

PRESENCE_SECONDS = 15  # three missed heartbeats


class Server(socketserver.ThreadingTCPServer):
    request_queue_size = 64

    def __init__(self, cfg):
        self.context = server_context(cfg)
        self.database = cfg["database"]
        accounts.initialize(self.database)
        self.lock = threading.Lock()
        # Queue chat writers before SQLite busy retries. Never hold during socket I/O.
        self.chat_writer = threading.Lock()
        self.sessions = {}
        self.files = FileRelay(self.sessions)  # Guarded by self.lock.
        self.connections = set()
        super().__init__((cfg.get("bind_address", cfg["server_address"]), cfg["tcp_port"]), Handler)

    def server_bind(self):
        limit_buffers(self.socket)  # Accepted connections inherit these sizes.
        super().server_bind()

    def online(self, session_id, address):
        """Count a heartbeat only from the address of that session's TLS connection."""
        now = time.monotonic()
        with self.lock:
            mine = next((h for h in self.sessions.values() if h.session_id == session_id), None)
            if mine is None or mine.client_address[0] != address:
                return None
            mine.last_seen = now
            return sorted(name for name, h in self.sessions.items() if now - h.last_seen < PRESENCE_SECONDS)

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
    def send(self, message, sequence=None):
        with self.send_lock:
            # A commit racing login belongs to either replay or live routing.
            if sequence is not None and sequence <= self.cutoff:
                return
            send_message(self.request, message, sender="server")
            if message["type"] == "MSG" and message["source"] != "history":
                self.offered.add(message["message_id"])

    def error(self, code, detail, **extra):
        self.send(dict(type="ERROR", code=code, detail=detail, **extra))

    def handle(self):
        self.send_lock = FairLock()
        self.last_seen = float("-inf")
        self.username = None
        self.cutoff = self.after = 0
        self.inflight = set()
        self.offered = set()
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
                    unfinished = self.server.files.drop(self)
                    logging.info("Session closed, active=%d", len(self.server.sessions))
                self.deliver(unfinished)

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
            if kind == "ERROR" and not (self.username and "transfer_id" in msg):
                return
            if self.username:
                if kind == "LOGOUT":
                    return
                if kind == "PING":
                    self.send(ping_reply(msg))
                elif kind in ("MSG", "GROUP_JOIN", "HISTORY", "DELIVERED", "READ", "TYPING"):
                    try:
                        self.chat_request(db, msg)
                    except ProtocolError as exc:
                        self.error(exc.code, str(exc))
                elif kind in ("SET_AVATAR", "GET_AVATAR"):
                    self.avatar_request(db, msg)
                elif kind.startswith("FILE_") or kind == "ERROR":
                    self.file_request(msg)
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

    def replay(self, db):
        # Bound outstanding replay frames so clients can send acknowledgements.
        room = 16 - len(self.inflight)
        if room and self.after < self.cutoff:
            rows = chat.pending(db, self.username, self.after, self.cutoff, room)
            for seq, mid, cid, sender, text, stamp in rows:
                self.send(dict(type="MSG", source="offline", message_id=mid,
                               conversation_id=cid, sender=sender, text=text, created_at=stamp))
                self.inflight.add(mid)
                self.after = seq
            if len(rows) < room:
                self.after = self.cutoff

    def route(self, user, event, sequence=None):
        with self.server.lock:
            peer = self.server.sessions.get(user)
        if peer:
            try:
                peer.send(event, sequence)
            except OSError:
                logging.info("Peer disconnected during routing")

    def avatar_request(self, db, msg):
        # Only the signed-in owner may update. GET is pull-based; no UDP data.
        if msg["type"] == "SET_AVATAR":
            user = self.username
            image = decode_avatar(msg["avatar"])
            accounts.set_avatar(db, user, image)
        else:
            user = msg["username"]
            image = accounts.get_avatar(db, user)
        self.send(dict(type="AVATAR", username=user, avatar=encode_avatar(image)))

    def file_request(self, msg):
        try:
            with self.server.lock:
                results = self.server.files.step(self, msg)
        except ProtocolError as exc:
            self.error(exc.code, str(exc), transfer_id=msg["transfer_id"])
            return
        self.deliver(results)

    def deliver(self, results):
        for peer, event in results:
            try:
                peer.send(event)
            except OSError:
                logging.info("Peer disconnected during file relay")

    def chat_request(self, db, msg):
        kind = msg["type"]
        if kind == "GROUP_JOIN":
            self.send(chat.join(db, self.username, msg["group_id"]))
        elif kind == "HISTORY":
            for item in chat.history(db, self.username, msg):
                self.send(item)
        elif kind == "TYPING":
            names = chat.private_names(db, msg["conversation_id"], self.username)
            self.route(next(name for name in names if name != self.username), msg)
        elif kind in ("DELIVERED", "READ"):
            mid = msg["message_id"]
            with self.send_lock:
                offered = mid in self.offered
            with self.server.chat_writer:
                author = chat.receipt(db, self.username, msg, offered)
            if kind == "DELIVERED":
                with self.send_lock:
                    self.offered.discard(mid)
            if author:
                event = dict(msg, recipient=self.username) if kind == "DELIVERED" else msg
                self.route(author, event)
            if kind == "DELIVERED" and msg["message_id"] in self.inflight:
                self.inflight.remove(msg["message_id"])
                self.replay(db)
        else:
            with self.server.chat_writer:
                ack, event, peers, sequence = chat.store(db, self.username, msg)
            try:
                self.send(ack)
            finally:
                for peer in peers:
                    self.route(peer, event, sequence)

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
                    self.cutoff = db.execute("SELECT coalesce(max(rowid),0) FROM messages").fetchone()[0]
                    self.request.settimeout(300)
                    send_message(self.request, dict(type="LOGIN_OK", session_id=self.session_id),
                                     sender="server")
            if self.username:
                self.replay(db)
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
        responder = Responder(cfg, server.server_address[1], server.online)
        threading.Thread(target=responder.run, daemon=True).start()
        print("Discovery", *responder.sock.getsockname(), flush=True)
        while not stop.is_set():
            server.handle_request()
    logging.info("Server stopped")


if __name__ == "__main__":
    main()
