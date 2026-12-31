"""Timed chat trials through R1. Run on laptop B while lab.peer runs on laptop A:

    python -m lab.trial lab/out/client/laptop-b.json lab/results/run1 --environment two-laptops

Each run sends 128-byte private messages at 10/s for 40 s. The file condition
also starts a 10 MiB transfer on the same connection at second 5. The program
says when to change the condition on R1. Finished runs are kept if it stops,
and starting it again with the same folder continues with the missing ones.

Every time is read from this laptop's clock. The delay of a message runs from
its scheduled send time until its DELIVERED receipt arrives, so time spent
waiting behind file data counts.
"""
import argparse
import base64
import csv
from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import subprocess
import threading
import time

from lab.peer import RECEIVER, SENDER, sign_in
from shared.protocol import MAX_CHUNK
from shared.tls import load_config

# condition name, R1 setting, transfer a file
CONDITIONS = [
    ("cap5", "cap 5", False),
    ("cap5+file", "cap 5", True),
    ("loss0", "loss 0", False),
    ("loss5", "loss 5", False),
    ("loss10", "loss 10", False),
    ("delay50", "delay 50", False),
]
FULL = dict(seconds=40, rate=10, message_bytes=128, file_bytes=10 * 2**20,
            file_start_s=5, warmup_s=2, drain_s=10, file_wait_s=120, repeats=3)
QUICK = {**FULL, "seconds": 8, "file_bytes": 2**20, "file_start_s": 2, "drain_s": 4, "repeats": 1}
CHAT_FIELDS = "condition run tick due_s sent_s delivered_s delay_ms failed".split()
FILE_FIELDS = "condition run bytes start_s end_s verified_mib_s result".split()
clock = time.perf_counter


class Trial:
    def __init__(self, client, plan, with_file):
        self.client, self.plan, self.with_file = client, plan, with_file
        self.chat = client.private_id(RECEIVER)
        self.rows = {}
        self.accepted, self.finished = threading.Event(), threading.Event()
        self.file = dict(bytes=plan["file_bytes"], result="not finished")
        self.closing = False

    def read(self):
        try:
            while True:
                event = self.client.receive()
                now, kind = clock(), event["type"]
                if kind == "DELIVERED" and event["message_id"] in self.rows:
                    self.rows[event["message_id"]].setdefault("delivered", now)
                elif kind == "FILE_ACCEPT":
                    self.accepted.set()
                elif kind == "FILE_OK":
                    self.file.update(end=now, result="verified")
                    self.finished.set()
                elif kind == "ERROR":
                    print("  Server reported:", event["detail"])
                    if "transfer_id" in event:
                        self.file["result"] = event["detail"]
                        self.finished.set()
        except (OSError, EOFError, ValueError) as exc:
            if not self.closing:
                print("  Connection lost:", exc)
                self.finished.set()

    def send_file(self, start):
        data, tid = os.urandom(self.plan["file_bytes"]), secrets.token_hex(16)
        digest = hashlib.sha256(data).hexdigest()
        time.sleep(max(0, start + self.plan["file_start_s"] - clock()))
        self.file["start"] = clock()
        try:
            self.client.send("FILE_START", transfer_id=tid, recipient=RECEIVER,
                             name="contention.bin", size=len(data), sha256=digest)
            if not self.accepted.wait(15):
                self.file["result"] = "not accepted"
                self.finished.set()
                return
            for index, at in enumerate(range(0, len(data), MAX_CHUNK)):
                chunk = base64.b64encode(data[at:at + MAX_CHUNK]).decode("ascii")
                self.client.send("FILE_DATA", transfer_id=tid, index=index, data=chunk)
            self.client.send("FILE_END", transfer_id=tid)
        except OSError as exc:
            self.file["result"] = f"send failed: {exc}"
            self.finished.set()

    def send_chat(self, start, seconds, rows):
        text = "x" * self.plan["message_bytes"]
        for tick in range(seconds * self.plan["rate"]):
            due = start + tick / self.plan["rate"]
            time.sleep(max(0, due - clock()))
            mid = secrets.token_hex(16)
            row = rows[mid] = dict(tick=tick, due=due)
            try:
                self.client.message(self.chat, text, mid)
                row["sent"] = clock()
            except (OSError, ValueError):
                pass    # The row stays without a receipt and counts as failed.

    def run(self):
        threading.Thread(target=self.read, daemon=True).start()
        self.send_chat(clock(), self.plan["warmup_s"], {})
        start = clock() + 0.5
        if self.with_file:
            threading.Thread(target=self.send_file, args=(start,), daemon=True).start()
        self.send_chat(start, self.plan["seconds"], self.rows)
        if self.with_file:
            self.finished.wait(self.plan["file_wait_s"])
        deadline = clock() + self.plan["drain_s"]
        while clock() < deadline and any("delivered" not in r for r in self.rows.values()):
            time.sleep(0.1)
        self.closing = True
        return start


def seconds(value, start):
    return "" if value is None else f"{value - start:.6f}"


def run_one(config, password, plan, condition, run, with_file):
    client = sign_in(config, SENDER, password)
    trial = Trial(client, plan, with_file)
    try:
        start = trial.run()
    finally:
        trial.closing = True
        try:
            client.logout()
        except OSError:
            pass
    chat, delays = [], []
    for row in list(trial.rows.values()):
        done = row.get("delivered")
        if done is not None:
            delays.append((done - row["due"]) * 1000)
        chat.append(dict(condition=condition, run=run, tick=row["tick"],
                         due_s=seconds(row["due"], start), sent_s=seconds(row.get("sent"), start),
                         delivered_s=seconds(done, start),
                         delay_ms="" if done is None else f"{delays[-1]:.3f}",
                         failed=int(done is None)))
    files = []
    if with_file:
        f = trial.file
        ok = f["result"] == "verified"
        rate = f["bytes"] / 2**20 / (f["end"] - f["start"]) if ok else None
        files.append(dict(condition=condition, run=run, bytes=f["bytes"],
                          start_s=seconds(f.get("start"), start), end_s=seconds(f.get("end"), start),
                          verified_mib_s=f"{rate:.4f}" if ok else "", result=f["result"]))
        print(f"  file: {f['result']}" + (f", {rate:.3f} MiB/s" if ok else ""))
    mean = f"{sum(delays) / len(delays):.1f} ms" if delays else "none"
    print(f"  chat: {len(chat)} sent, {len(chat) - len(delays)} failed, mean delay {mean}")
    return chat, files


def append(path, fields, rows):
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fields, lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerows(rows)


def finished_runs(path):
    if not path.exists():
        return set()
    with path.open(newline="", encoding="utf-8") as f:
        return {(row["condition"], int(row["run"])) for row in csv.DictReader(f)}


def set_r1(setting, command):
    label = setting.replace(" ", "")
    if command:
        subprocess.run([*command.split(), *setting.split()], check=True, stdout=subprocess.DEVNULL)
        return
    print(f"\nOn R1 run:  sudo bash lab/impair.sh {setting}")
    while input("Type the LABEL it prints: ").strip().lower() != label:
        print(f"R1 should print LABEL: {label}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("config")
    parser.add_argument("output", type=Path)
    parser.add_argument("--environment", required=True, choices=["two-laptops", "one-laptop", "simulated"],
                        help="where this really ran. Printed on every plot")
    parser.add_argument("--quick", action="store_true",
                        help="short practice runs, not for the report")
    parser.add_argument("--password", help="asked for if left out")
    parser.add_argument("--r1-command", help="command that applies a setting on R1, instead of asking")
    args = parser.parse_args()

    config = load_config(args.config)
    plan = QUICK if args.quick else FULL
    about = dict(environment=args.environment, quick=args.quick, **plan,
                 conditions=[c[0] for c in CONDITIONS], python=platform.python_version(),
                 os=platform.platform(), clock="perf_counter on the sender")
    args.output.mkdir(parents=True, exist_ok=True)
    about_file = args.output / "config.json"
    if about_file.exists():
        if json.loads(about_file.read_text(encoding="utf-8")) != about:
            raise SystemExit(f"{args.output} holds runs with other settings. Use a new folder.")
    else:
        about_file.write_text(json.dumps(about, indent=2) + "\n", encoding="utf-8")

    password = args.password or getpass.getpass("Password for the test accounts: ")
    done = finished_runs(args.output / "chat.csv")
    current = None
    for setting in dict.fromkeys(c[1] for c in CONDITIONS):
        group = [c for c in CONDITIONS if c[1] == setting]
        for run in range(1, plan["repeats"] + 1):
            for name, _, with_file in group:
                if (name, run) in done:
                    continue
                if current != setting:
                    set_r1(setting, args.r1_command)
                    current = setting
                print(f"{datetime.now(timezone.utc):%H:%M:%S} UTC  {name}, run {run}", flush=True)
                chat, files = run_one(config, password, plan, name, run, with_file)
                if files:
                    append(args.output / "files.csv", FILE_FIELDS, files)
                append(args.output / "chat.csv", CHAT_FIELDS, chat)
    set_r1("clear", args.r1_command)
    print(f"\nAll runs finished. Next: python -m lab.report {args.output}")


if __name__ == "__main__":
    main()
