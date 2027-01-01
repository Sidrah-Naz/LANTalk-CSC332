"""Heartbeats against a running server, with a short interval to save time."""
import queue
import socket
import threading
import time

from client import presence
from server.main import PRESENCE_SECONDS, Server
from shared.protocol import encode_message
from test_server import clients, config, live


def wait_for(events, check):
    end = time.monotonic() + 5
    while time.monotonic() < end:
        event = events.get(timeout=5)
        if check(event):
            return
    raise AssertionError("Expected presence event did not arrive")


def test_contacts_follow_sessions(live):
    events, stopped = queue.Queue(), threading.Event()
    endpoint = "127.0.0.1", live["udp_port"]
    threads = []
    with clients(live, "first_user", "second_user") as (first, second):
        for client, publish in ((first, events.put), (second, lambda event: None)):
            threads.append(threading.Thread(target=presence.run, args=(
                endpoint, client.session_id, publish, stopped, 0.2)))
            threads[-1].start()
        try:
            wait_for(events, lambda e: e.get("users") == ["first_user", "second_user"])
            second.close()
            wait_for(events, lambda e: e.get("users") == ["first_user"])
            first.close()  # The server now ignores this session, like three lost replies.
            wait_for(events, lambda e: e["type"] == "PRESENCE_LOST")
        finally:
            stopped.set()
            for thread in threads:
                thread.join()


def test_unknown_session_gets_no_answer(live):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(0.5)
        beat = dict(type="HEARTBEAT", session_id="guessed")
        sock.sendto(encode_message(beat, sender="client", transport="udp"), ("127.0.0.1", live["udp_port"]))
        try:
            assert not sock.recv(2048)
        except TimeoutError:
            pass


def test_address_and_expiry():
    """Call Server.online directly with stand-in sessions."""
    class Session:
        def __init__(self, session_id, address, last_seen):
            self.session_id, self.client_address, self.last_seen = session_id, (address, 1), last_seen

    server = Server.__new__(Server)
    server.lock = threading.Lock()
    now = time.monotonic()
    server.sessions = dict(me=Session("a", "10.1.5.2", float("-inf")),
                           recent=Session("b", "10.1.5.35", now - 5),
                           stale=Session("c", "10.1.5.35", now - PRESENCE_SECONDS - 1))
    assert server.online("a", "10.1.5.35") is None  # copied ID from another address
    assert server.online("a", "10.1.5.2") == ["me", "recent"]
