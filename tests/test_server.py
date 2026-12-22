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
    cfg.update(tcp_port=0, certificate=str(keys / "server.crt"),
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
                except TimeoutError:
                    proc.kill()
                    raise
            assert line.startswith("Listening "), line
            yield dict(config, tcp_port=int(line.split()[-1]))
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
