"""File relay rules and complete transfers over TLS."""
import hashlib
import os
import threading
import time

import pytest

from client.desktop_session import Session
from client.transfers import safe_name
from shared.fairlock import FairLock
from shared.protocol import MAX_FILE
from shared.tls import connect_tls
from test_server import PASSWORD, auth, clients, config, heartbeat, live


def wait(check, seconds=15):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "Timed out"
        time.sleep(0.005)


def offer(client, recipient, tid, data=b"abc", **changes):
    fields = dict(transfer_id=tid, recipient=recipient, name="a.bin", size=len(data),
                  sha256=hashlib.sha256(data).hexdigest())
    client.send("FILE_START", **fields | changes)


def test_relay_rules(live):
    with clients(live, "anna", "beth", "cara") as (a, b, c):
        offer(a, "nobody", "t0")
        assert a.receive()["transfer_id"] == "t0"
        offer(a, "anna", "t0")
        assert a.receive()["code"] == 400
        offer(a, "beth", "t0", size=MAX_FILE + 1)
        assert a.receive()["code"] == 413

        offer(a, "beth", "t1")
        assert b.receive()["sender"] == "anna"
        offer(c, "beth", "t2")  # beth is busy
        assert c.receive()["code"] == 403
        c.send("FILE_ACCEPT", transfer_id="t1", accepted=True)  # not cara's transfer
        assert c.receive()["code"] == 403
        b.send("FILE_ACCEPT", transfer_id="t1", accepted=True)
        assert a.receive()["accepted"] is True
        a.send("FILE_DATA", transfer_id="t1", index=0, data="YWJj")
        a.send("FILE_END", transfer_id="t1")
        assert [b.receive()["type"] for _ in range(2)] == ["FILE_DATA", "FILE_END"]
        b.send("FILE_OK", transfer_id="t1")
        assert a.receive()["type"] == "FILE_OK"
        offer(a, "beth", "t1")  # an ID works once
        assert a.receive()["code"] == 400
        for client in (a, b, c):
            heartbeat(client)


@pytest.mark.parametrize("kind,fields", [
    ("FILE_DATA", dict(index=1, data="YWJj")),    # wrong order
    ("FILE_DATA", dict(index=0, data="YWJjZA==")),  # longer than offered
    ("FILE_END", {}),                               # too early
    ("FILE_OK", {}),                                # wrong direction
])
def test_broken_transfer_ends_for_both(config, tmp_path, kind, fields):
    from test_server import running

    cfg = dict(config, database=str(tmp_path / "accounts.db"))
    with running(cfg) as live, clients(live, "anna", "beth") as (a, b):
        offer(a, "beth", "t1")
        b.receive()
        b.send("FILE_ACCEPT", transfer_id="t1", accepted=True)
        a.receive()
        a.send(kind, transfer_id="t1", **fields)
        assert a.receive()["type"] == b.receive()["type"] == "ERROR"
        a.send("FILE_DATA", transfer_id="t1", index=1, data="YWJj")  # already on its way
        heartbeat(a)  # no second error, and the connection survives
        offer(a, "beth", "t2")
        assert b.receive()["type"] == "FILE_START"


@pytest.fixture
def pair(live, tmp_path):
    """Two signed-in desktop sessions without windows, and their download folders."""
    names = "sender", "receiver"
    with connect_tls(live) as sock:
        for name in names:
            auth(sock, name, "REGISTER")  # exists already after the first test
    sessions = []
    try:
        for name in names:
            session = Session(dict(live, downloads=str(tmp_path / name)), name, PASSWORD, False)
            sessions.append(session)
            assert session.events.get(timeout=15)["type"] == "LOGIN_OK"
        yield *sessions, tmp_path
    finally:
        for session in sessions:
            session.stop()


def begin(a, b, path, choice="ACCEPT"):
    wait(lambda: not a.transfers.busy and not b.transfers.busy)
    sent = a.transfers.offer(path, "receiver")
    wait(lambda: sent.id in b.transfers.items)
    if choice:
        b.transfers.tell(sent.id, choice)
    return sent, b.transfers.items[sent.id]


def finish(*items):
    wait(lambda: all(item.ended for item in items))
    return tuple(item.state for item in items)


@pytest.mark.parametrize("size", [0, 1, 24_576, 24_577, 3_000_000])
def test_saved_file_is_identical(pair, size):
    a, b, folder = pair
    source = folder / "my notes.txt"
    source.write_bytes(os.urandom(size))
    for _ in range(2):  # The second copy must not replace the first.
        sent, received = begin(a, b, source)
        assert finish(sent, received) == ("verified", "saved"), (sent.detail, received.detail)
        assert received.path.read_bytes() == source.read_bytes()
        assert sent.done == received.done == size
    assert sorted(p.name for p in (folder / "receiver").iterdir()) == ["my notes (1).txt", "my notes.txt"]


def test_stopped_transfers_leave_nothing(pair):
    a, b, folder = pair
    source = folder / "large.bin"
    source.write_bytes(os.urandom(30_000_000))
    assert finish(*begin(a, b, source, "DECLINE")) == ("declined", "declined")
    for canceller, expected in ((a, ("cancelled", "failed")), (b, ("failed", "cancelled"))):
        sent, received = begin(a, b, source)
        wait(lambda: received.done)
        canceller.transfers.tell(sent.id, "CANCEL")
        assert finish(sent, received) == expected
    # Different bytes of the same length after the offer. Only SHA-256 can notice.
    sent, received = begin(a, b, source, None)
    source.write_bytes(os.urandom(30_000_000))
    b.transfers.tell(sent.id, "ACCEPT")
    assert finish(sent, received) == ("failed", "failed") and "SHA-256" in received.detail
    sent, received = begin(a, b, source)
    wait(lambda: received.done)
    a.stop()
    assert finish(received) == ("failed",)
    assert list((folder / "receiver").iterdir()) == []


def test_chat_during_transfer(pair):
    a, b, folder = pair
    source = folder / "large.bin"
    source.write_bytes(os.urandom(30_000_000))
    sent, received = begin(a, b, source)
    wait(lambda: received.done)
    a.client.message(a.client.private_id("receiver"), "still here")
    while (event := b.events.get(timeout=5))["type"] != "MSG":
        pass
    assert event["text"] == "still here" and not received.ended
    assert finish(sent, received) == ("verified", "saved")


def test_busy_traffic_both_ways(pair):
    """Reading and writing one TLS connection at once used to break it now and then."""
    a, b, folder = pair
    source = folder / "large.bin"
    source.write_bytes(os.urandom(20_000_000))
    for _ in range(3):
        sent, received = begin(a, b, source)
        while not (sent.ended and received.ended):
            for session, peer in ((a, "receiver"), (b, "sender")):
                session.client.message(session.client.private_id(peer), "x" * 200)
            time.sleep(0.001)
        assert finish(sent, received) == ("verified", "saved"), (sent.detail, received.detail)


def test_safe_names():
    assert safe_name("notes.pdf") == "notes.pdf"
    assert safe_name('a<b>|"?.txt') == "a_b____.txt"
    assert safe_name("CON.txt") == "_CON.txt" and safe_name("nul") == "_nul"
    assert safe_name("report. .") == "report" and safe_name(" . ") == "file"
    assert safe_name("photo\u202egpj.exe") == "photo_gpj.exe"  # hides the real extension


def test_fair_lock_gives_chat_its_turn():
    lock, chunks, stop = FairLock(), [0], threading.Event()

    def file_loop():
        while not stop.is_set():
            with lock:
                chunks[0] += 1
                time.sleep(0.001)

    thread = threading.Thread(target=file_loop)
    thread.start()
    wait(lambda: chunks[0] > 3)
    for _ in range(20):
        before = chunks[0]
        with lock:
            assert chunks[0] - before <= 2
    stop.set()
    thread.join()
