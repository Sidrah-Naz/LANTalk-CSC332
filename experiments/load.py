"""Timed loopback trials against disposable LANTalk servers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import queue
import secrets
import subprocess
import sys
import tempfile
import threading
import time

from client.network import Client
from server.devcert import generate
from shared.tls import ROOT

CLOCK = time.perf_counter_ns
SECOND = 1_000_000_000
CONDITIONS = [2, 10, 20]
SECONDS = 60
RATE = 2
REPEATS = 3
TEXT = "x" * 128


@contextmanager
def server():
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        keys = folder / "keys"
        generate(keys)
        cfg = json.loads((ROOT / "config/example.json").read_text())
        cfg.update(tcp_port=0, database=str(folder / "run.db"),
                   certificate=str(keys / "server.crt"), private_key=str(keys / "server.key"),
                   ca_certificate=str(keys / "ca.crt"))
        path = folder / "run.json"
        path.write_text(json.dumps(cfg), encoding="utf8")
        with subprocess.Popen([sys.executable, "-m", "server.main", str(path)],
                              cwd=ROOT, stdout=subprocess.PIPE, text=True) as proc:
            try:
                ready = proc.stdout.readline().split()
                if not ready or ready[0] != "Listening":
                    raise RuntimeError("Server startup failed")
                cfg["tcp_port"] = int(ready[-1])
                yield cfg
            finally:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise


def enroll(client, index):
    name, password = f"bench_{index}", secrets.token_urlsafe(24)
    if client.register(name, password)["type"] != "REGISTER_OK":
        raise RuntimeError("Registration failed")
    if client.login(name, password)["type"] != "LOGIN_OK":
        raise RuntimeError("Login failed")


def reader(client, index, events, stop):
    try:
        while not stop.is_set():
            event = client.receive()
            stamp = CLOCK()
            events.put((index, stamp, event))
            if event["type"] == "MSG":
                client.delivered(event)
    except (OSError, EOFError, ValueError) as exc:
        if not stop.is_set():
            events.put((index, CLOCK(), {"type": type(exc).__name__}))


def phase(clients, events, duration):
    n = len(clients)
    start = CLOCK()
    end = start + duration * SECOND
    rows = {}
    for tick in range(duration * RATE):
        due = start + tick * SECOND // RATE
        time.sleep(max(0, (due - CLOCK()) / SECOND))
        for i, client in enumerate(clients):
            peer = (i + 1) % n
            recipient = clients[peer].username
            if not recipient:
                raise RuntimeError(f"Client {peer} disconnected before tick {tick}")
            cid = client.private_id(recipient)
            mid = secrets.token_hex(16)
            row = rows[mid] = dict(sender=i, tick=tick, message_id=mid, due_ns=due-start)
            before = CLOCK()
            if before >= end:
                row["failure"] = "missed_slot"
                continue
            try:
                client.message(cid, TEXT, mid)
                row["sent_ns"] = before - start
            except OSError:
                row["failure"] = "send_error"
    time.sleep(max(0, (end - CLOCK()) / SECOND))
    # Reader threads timestamp events immediately, independently of aggregation.
    deadline = end + 5 * SECOND
    remaining = 3 * sum("sent_ns" in row for row in rows.values())
    while remaining:
        try:
            i, stamp, event = events.get(timeout=max(0, (deadline - CLOCK()) / SECOND))
        except queue.Empty:
            break
        kind = event["type"]
        if stamp > deadline:
            break
        if kind not in ("MSG", "STORED", "DELIVERED"):
            raise RuntimeError(f"Unexpected event {kind} on client {i}")
        row = rows[event["message_id"]]
        sender = row["sender"]
        expected = (sender + 1) % n if kind == "MSG" else sender
        if i != expected or (kind == "MSG" and
                            (event["text"] != TEXT or event["sender"] != clients[sender].username)):
            raise RuntimeError("Incorrect routing or payload")
        key = kind.lower() + "_ns"
        if key in row:
            raise RuntimeError("Unexpected duplicate")
        row[key] = stamp - start
        remaining -= 1
    for row in rows.values():
        if not all(k in row for k in ("msg_ns", "stored_ns", "delivered_ns")):
            row.setdefault("failure", "timeout")
    return rows.values()


def trial(n):
    with server() as cfg, ExitStack() as stack:
        clients = [stack.enter_context(closing(Client(cfg))) for _ in range(n)]
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(enroll, clients, range(n)))
        events, stop = queue.Queue(), threading.Event()
        workers = [threading.Thread(target=reader, args=(c, i, events, stop))
                   for i, c in enumerate(clients)]
        for worker in workers:
            worker.start()
        try:
            if any("failure" in r for r in phase(clients, events, 2)):
                raise RuntimeError("Warm-up failed")
            return phase(clients, events, SECONDS)
        finally:
            stop.set()
            for client in clients:
                client.close()
            for worker in workers:
                worker.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--environment", required=True, choices=["cloud", "local"])
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    config = dict(environment=args.environment + " loopback", os=platform.platform(),
                  python=platform.python_version(), clients=CONDITIONS, runs=REPEATS,
                  seconds=SECONDS, rate_per_client=RATE, payload_bytes=len(TEXT),
                  warmup_seconds=2, drain_seconds=5, clock="perf_counter_ns")
    with (args.output / "config.json").open("x") as f:
        json.dump(config, f, indent=2)
    with (args.output / "load.csv").open("x", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=(
            "clients run start_utc sender tick message_id due_ns sent_ns stored_ns "
            "msg_ns delivered_ns failure").split(), lineterminator="\n")
        writer.writeheader()
        for n in CONDITIONS:
            for run in range(1, REPEATS + 1):
                stamp = datetime.now(timezone.utc).isoformat()
                print(stamp, n, run, flush=True)
                rows = trial(n)
                for row in rows:
                    writer.writerow(dict(clients=n, run=run, start_utc=stamp, **row))
                f.flush()
                print("completed", len(rows), "failed", sum("failure" in r for r in rows), flush=True)


if __name__ == "__main__":
    main()
