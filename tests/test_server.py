from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, closing, ExitStack
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import ssl
import subprocess
import sys
import time

import pytest

from server.devcert import generate
from shared.framing import HEADER, MAX_BODY
from shared.protocol import receive_message, send_message
from shared.tls import ROOT, connect_tls

PASSWORD = secrets.token_urlsafe(20)


@pytest.fixture(scope="module")
def config(tmp_path_factory):
    root = tmp_path_factory.mktemp("tls")
    keys = root / "keys"
    generate(keys)
    cfg = json.loads((ROOT / "config/example.json").read_text())
    cfg.update(tcp_port=0, udp_port=0, certificate=str(keys / "server.crt"),
               private_key=str(keys / "server.key"), ca_certificate=str(keys / "ca.crt"),
               database=str(root / "accounts.db"))
    return cfg


@contextmanager
def running(config):
    path = Path(config["database"]).with_suffix(".json")
    path.write_text(json.dumps(config), encoding="utf-8")
    with subprocess.Popen([sys.executable, "-m", "server.main", str(path)], cwd=ROOT,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        try:
            with ThreadPoolExecutor(1) as reader:
                ready = reader.submit(proc.stdout.readline)
                try:
                    line = ready.result(timeout=10)
                    udp = proc.stdout.readline().split()
                except TimeoutError:
                    proc.kill()
                    raise
            assert line.startswith("Listening "), line
            yield dict(config, tcp_port=int(line.split()[-1]), udp_port=int(udp[-1]))
            assert proc.poll() is None
        finally:
            proc.terminate()
            try:
                logs = proc.communicate(timeout=10)[1]
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
            assert "Traceback" not in logs and PASSWORD not in logs
            if os.name != "nt":
                assert proc.returncode == 0 and "Server stopped" in logs, logs


@pytest.fixture
def live(config):
    with running(config) as cfg:
        yield cfg


def ask(sock, kind, **fields):
    send_message(sock, dict(type=kind, **fields), sender="client")
    return receive_message(sock, sender="server")


def auth(sock, username, kind="LOGIN", password=PASSWORD):
    return ask(sock, kind, username=username, password=password)


def enroll(sock, name):
    assert auth(sock, name, "REGISTER") == {"type": "REGISTER_OK"}
    response = auth(sock, name)
    assert response["type"] == "LOGIN_OK"
    return response["session_id"]


def ping(sock):
    assert ask(sock, "PING", nonce="probe") == dict(type="PONG", nonce="probe")


def test_trust_and_name(live, tmp_path):
    generate(tmp_path / "other")
    for override in [dict(tls_server_name="wrong.invalid"),
                     dict(ca_certificate=tmp_path / "other/ca.crt")]:
        with pytest.raises(ssl.SSLCertVerificationError):
            connect_tls(live | override)
    with connect_tls(live) as sock:
        assert sock.version() in ("TLSv1.2", "TLSv1.3")


def test_access(live):
    with connect_tls(live) as sock:
        assert ask(sock, "HISTORY", conversation_id="c")["code"] == 401
        assert ask(sock, "PING", nonce="probe")["code"] == 401
        assert auth(sock, "bad name", "REGISTER")["code"] == 400
        assert auth(sock, "alice", "REGISTER", "short")["code"] == 400
        assert auth(sock, "alice", "REGISTER")["type"] == "REGISTER_OK"
        assert auth(sock, "alice", "REGISTER")["code"] == 403
        assert auth(sock, "alice", password=PASSWORD + "!")["code"] == 401
        assert auth(sock, "alice")["type"] == "LOGIN_OK"
        assert auth(sock, "alice")["code"] == 403
        ping(sock)


def test_restart(config):
    with running(config) as cfg, connect_tls(cfg) as sock:
        old = enroll(sock, "persist")
    with running(config) as cfg, connect_tls(cfg) as sock:
        assert auth(sock, "persist")["session_id"] != old
        ping(sock)


@pytest.mark.parametrize("logout", [True, False])
def test_release(live, logout):
    user = f"cleanup_{logout}"
    with connect_tls(live) as first, connect_tls(live) as second:
        old = enroll(first, user)
        assert auth(second, user)["code"] == 403
        if logout:
            send_message(first, {"type": "LOGOUT"}, sender="client")
            assert first.recv(1) == b""
        else:
            first.close()
        for _ in range(3):
            result = auth(second, user)
            if result["type"] == "LOGIN_OK":
                break
            time.sleep(0.1)
        assert result["session_id"] != old
        ping(second)


def test_bad_frames_isolated(live):
    with connect_tls(live) as good:
        enroll(good, "survivor")
        for wire, code in [(HEADER.pack(1) + b"{", 400), (HEADER.pack(MAX_BODY + 1), 413)]:
            with connect_tls(live) as bad:
                bad.sendall(wire)
                assert receive_message(bad, sender="server")["code"] == code
                assert bad.recv(1) == b""
            ping(good)
        with connect_tls(live) as fresh:
            assert ask(fresh, "PING", nonce="n")["code"] == 401


def test_twenty_live_sessions(live):
    with ExitStack() as stack, ThreadPoolExecutor(20) as pool:
        clients = [stack.enter_context(connect_tls(live, timeout=45)) for _ in range(20)]
        names = [f"load_{i}" for i in range(20)]
        ids = list(pool.map(enroll, clients, names))
        assert len(set(ids)) == 20
        # No client closes before all logins and authenticated exchanges finish.
        list(pool.map(ping, clients))
        with closing(sqlite3.connect(live["database"])) as db:
            rows = db.execute("SELECT salt,digest,iterations FROM accounts "
                              "WHERE username GLOB 'load_*'").fetchall()
            assert len({salt for salt, _, _ in rows}) == 20
            assert len({digest for _, digest, _ in rows}) == 20
            assert all(len(d) == 32 and n == 600_000 for _, d, n in rows)


def test_competing_clients(live):
    with connect_tls(live) as a, connect_tls(live) as b, ThreadPoolExecutor(2) as pool:
        for kind, success in [("REGISTER", "REGISTER_OK"), ("LOGIN", "LOGIN_OK")]:
            results = list(pool.map(lambda sock: auth(sock, "contended", kind), [a, b]))
            assert {r["type"] for r in results} == {"ERROR", success}
            assert next(r["code"] for r in results if r["type"] == "ERROR") == 403


def test_stalled_handshake(live):
    with socket.create_connection((live["server_address"], live["tcp_port"]), 3):
        with connect_tls(live) as sock:
            assert ask(sock, "PING", nonce="n")["code"] == 401


@contextmanager
def clients(cfg, *names, register=True):
    from client.network import Client

    with ExitStack() as stack:
        users = []
        for name in names:
            client = stack.enter_context(closing(Client(cfg)))
            if register:
                assert client.register(name, PASSWORD)["type"] == "REGISTER_OK"
            assert client.login(name, PASSWORD)["type"] == "LOGIN_OK"
            users.append(client)
        yield users


def page(client, cid, before=None):
    client.history(cid, before)
    events = []
    while True:
        item = client.receive()
        assert item["conversation_id"] == cid
        if item["type"] == "HISTORY_END":
            return events, item["more"]
        assert item["type"] == "MSG" and item["source"] == "history"
        events.append(item)


def test_private_chat(live):
    with clients(live, "amy", "bob", "eve") as (a, b, e):
        cid = a.private_id("bob")
        text = "سلام 🌍"
        mid = a.message(cid, text)
        ack = a.receive()
        assert ack["type"] == "STORED" and ack["message_id"] == mid
        with closing(sqlite3.connect(live["database"])) as db:
            query = "SELECT delivered_at,read_at FROM deliveries WHERE message_id=?"
            assert db.execute(query, (mid,)).fetchone() == (None, None)
            event = b.receive()
            assert event == dict(type="MSG", conversation_id=cid, message_id=mid,
                                 text=text, sender="amy", source="live", created_at=ack["created_at"])
            e.history(cid)
            assert e.receive()["code"] == 403
            e.delivered(event)
            assert e.receive()["code"] == 403
            b.delivered(event)
            assert a.receive() == dict(type="DELIVERED", recipient="bob",
                                       conversation_id=cid, message_id=mid)
            delivered, read = db.execute(query, (mid,)).fetchone()
            assert delivered and read is None
        a.message(cid, text, mid)
        assert a.receive() == ack
        a.message(cid, "changed", mid)
        assert a.receive()["code"] == 400
        items, more = page(b, cid)
        assert not more and items == [dict(event, source="history")]
        with pytest.raises(ValueError):
            b.delivered(items[0])
        a.message(a.private_id("unknown"), "hello")
        assert a.receive()["code"] == 400
        e.message(cid, "forged")
        assert e.receive()["type"] == "ERROR"


def test_group_permissions(live):
    with clients(live, "ann", "ben", "cam", "dan") as (a, b, c, d):
        cid = "g:lab"
        for client in (a, b, c):
            client.join("lab")
            assert client.receive()["conversation_id"] == cid
        mid = a.message(cid, "group only")
        assert a.receive()["message_id"] == mid
        for peer in (b, c):
            event = peer.receive()
            assert event["sender"] == "ann" and event["message_id"] == mid
            peer.delivered(event)
            assert a.receive()["recipient"] == peer.username
        d.history(cid)
        assert d.receive()["code"] == 403
        d.message(cid, "blocked")
        assert d.receive()["code"] == 403
        d.join("../")
        assert d.receive()["code"] == 400
        d.join("lab")
        assert d.receive()["type"] == "GROUP_JOINED"
        assert page(d, cid) == ([], False)
        d.history(cid, mid)
        assert d.receive()["code"] == 400
        private = a.private_id("ben")
        a.message(private, "private only")
        assert a.receive()["type"] == "STORED"
        assert b.receive()["conversation_id"] == private
        assert [m["text"] for m in page(c, cid)[0]] == ["group only"]
        b.history(private, mid)
        assert b.receive()["code"] == 400


def test_concurrent_exchange(live):
    with clients(live, "red", "blue", "green") as peers:
        for client in peers:
            client.join("colors")
            assert client.receive()["type"] == "GROUP_JOINED"

        def exchange(client):
            sent = {client.message("g:colors", str(i)) for i in range(5)}
            events = [client.receive() for _ in range(15)]
            assert {m["message_id"] for m in events if m["type"] == "STORED"} == sent
            incoming = [m for m in events if m["type"] == "MSG"]
            assert all(m["sender"] != client.username for m in incoming)
            return {m["message_id"] for m in incoming} | sent

        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(exchange, peers))
        assert len(results[0]) == 15 and results[0] == results[1] == results[2]


def test_history_restart_and_paging(config):
    names = ("first", "second")
    with running(config) as cfg, clients(cfg, *names) as (a, b):
        cid = a.private_id("second")
        sent = [a.message(cid, str(i)) for i in range(51)]
        assert [a.receive()["message_id"] for _ in sent] == sent
        received = [b.receive() for _ in sent]
        assert [event["message_id"] for event in received] == sent
        for event in received:
            assert b.accept(event)
        assert [a.receive()["message_id"] for _ in sent] == sent
    with running(config) as cfg, clients(cfg, *names, register=False) as (a, b):
        newest, more = page(b, cid)
        assert more and [m["message_id"] for m in newest] == sent[1:]
        older, more = page(a, cid, newest[0]["message_id"])
        assert not more and [m["message_id"] for m in older] == sent[:1]


def test_spoof_and_relay_budget(live):
    from shared.protocol import encode_message

    with clients(live, "real", "target", "spoof") as (a, b, c):
        cid = a.private_id("target")
        forged = dict(type="MSG", conversation_id=cid, sender="real",
                      message_id="fake", text="impersonation")
        body = json.dumps(forged).encode()
        c.sock.sendall(HEADER.pack(len(body)) + body)
        assert c.receive()["code"] == 400
        msg = dict(type="MSG", conversation_id=cid, message_id="big", text="x")
        msg["text"] += "x" * (MAX_BODY - len(encode_message(msg, sender="client")))
        a.message(cid, msg["text"], "big")
        assert a.receive()["code"] == 413
        a.message(cid, "accepted")
        assert a.receive()["type"] == "STORED"
        assert b.receive()["text"] == "accepted"
        assert [item["text"] for item in page(b, cid)[0]] == ["accepted"]


def heartbeat(client):
    nonce = client.ping()
    assert client.receive() == dict(type="PONG", nonce=nonce)
    assert client.probe is None


def test_offline_window_restart(config):
    names = ("writer", "absent", "outsider")
    with running(config) as cfg:
        with clients(cfg, *names) as (writer, absent, outsider):
            for member in (writer, absent):
                member.join("postbox")
                assert member.receive()["type"] == "GROUP_JOINED"
        with clients(cfg, "writer", register=False) as (writer,):
            cid = writer.private_id("absent")
            ids = [writer.message(cid, str(i)) for i in range(19)]
            ids.append(writer.message("g:postbox", "group"))
            assert [writer.receive()["message_id"] for _ in ids] == ids
    with running(config) as cfg, clients(cfg, *names, register=False) as (writer, absent, outsider):
        heartbeat(outsider)
        # The last pending message is outside the initial replay window.
        absent.send("DELIVERED", conversation_id="g:postbox", message_id=ids[-1])
        for i, mid in enumerate(ids):
            if i == 16:
                assert absent.receive()["code"] == 403
            msg = absent.receive()
            assert msg["source"] == "offline" and msg["message_id"] == mid
            assert absent.accept(msg)
            receipt = writer.receive()
            assert receipt["type"] == "DELIVERED" and receipt["message_id"] == mid
        absent.read(msg)
        assert absent.receive()["code"] == 403
        heartbeat(absent)
    with running(config) as cfg, clients(cfg, "absent", register=False) as (absent,):
        heartbeat(absent)
        assert len(page(absent, cid)[0]) == 19


def test_lost_ack_and_history_merge(config):
    from client.network import Client

    with running(config) as cfg, clients(cfg, "orig", "rejoin") as (sender, receiver):
        cid = sender.private_id("rejoin")
        mid = sender.message(cid, "retry")
        assert sender.receive()["type"] == "STORED"
        event = receiver.receive()
        # Simulate a display update followed by connection loss before DELIVERED.
        inbox = {(receiver.username, cid, mid): event}
        receiver.close()
    with running(config) as cfg, closing(Client(cfg, inbox)) as receiver:
        assert receiver.login("rejoin", PASSWORD)["type"] == "LOGIN_OK"
        replay = receiver.receive()
        assert replay["source"] == "offline" and replay["message_id"] == mid
        assert not receiver.accept(replay)
        heartbeat(receiver)
        assert not receiver.accept(page(receiver, cid)[0][0])
        assert len(inbox) == 1


def test_receipt_permissions_and_retries(live):
    with clients(live, "author", "reader", "forger") as (a, b, e):
        cid = a.private_id("reader")
        mid = a.message(cid, "open me")
        assert a.receive()["type"] == "STORED"
        msg = b.receive()
        b.read(msg)
        assert b.receive()["code"] == 403
        assert b.accept(msg)
        assert a.receive()["type"] == "DELIVERED"
        for peer, forged in [(e, msg), (a, msg), (b, dict(msg, message_id="wrong")),
                             (b, dict(msg, conversation_id="g:other"))]:
            peer.read(forged)
            assert peer.receive()["code"] == 403
        b.read(msg)
        assert a.receive() == dict(type="READ", conversation_id=cid, message_id=mid)
        b.read(msg)
        b.delivered(msg)
        heartbeat(b)
        heartbeat(a)
        with closing(sqlite3.connect(live["database"])) as db:
            delivered, read = db.execute(
                "SELECT delivered_at,read_at FROM deliveries WHERE message_id=?", (mid,)).fetchone()
            assert delivered and read >= delivered


def test_typing_expiry_and_disconnect(live):
    with clients(live, "typist", "watcher", "other") as (a, b, e):
        cid = a.private_id("watcher")
        e.typing(cid, True)
        assert e.receive()["code"] == 400
        for active in (True, False, True):
            a.typing(cid, active)
            assert b.receive()["type"] == "TYPING"
            assert b.is_typing(cid) is active
        time.sleep(1)
        a.typing(cid, True)
        assert b.receive()["active"]
        a.close()
        time.sleep(2.2)
        assert b.is_typing(cid)
        time.sleep(0.9)
        assert not b.is_typing(cid)
        heartbeat(e)
        with clients(live, "typist", register=False) as (again,):
            heartbeat(again)
        with closing(sqlite3.connect(live["database"])) as db:
            assert db.execute("SELECT count(*) FROM messages WHERE conversation_id=?",
                              (cid,)).fetchone()[0] == 0


def test_simultaneous_receipts(live):
    with clients(live, "north", "south") as (a, b):
        cid = a.private_id("south")

        def exchange(client):
            mid = client.message(cid, client.username)
            seen = set()
            for _ in range(4):
                event = client.receive()
                seen.add(event["type"])
                if event["type"] == "MSG":
                    assert client.accept(event)
                    client.read(event)
                else:
                    assert event["message_id"] == mid
            assert seen == {"MSG", "STORED", "DELIVERED", "READ"}

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(exchange, (a, b)))


def test_probe_timeout(live):
    with clients(live, "timeout_user") as (a,):
        # Simulate a stalled receive loop. No PONG is processed by the deadline.
        a.ping(timeout=0.15)
        timer = a.probe[1]
        timer.join(2)
        assert a.username is None and a.sock.fileno() == -1
        with clients(live, "timeout_user", register=False) as (again,):
            heartbeat(again)
