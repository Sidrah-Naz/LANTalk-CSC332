"""Time real typing and read events between two Tk windows on one host."""
import argparse
import csv
from datetime import datetime, timezone
from pathlib import Path
import secrets
import time
import tkinter as tk

from client.gui import Desktop
from experiments.load import CLOCK, REPEATS, server

COUNT = 100
WARMUP = 3


def trial(root, cfg, run, writer, environment):
    sender = Desktop(tk.Toplevel(root), cfg)
    peer = Desktop(tk.Toplevel(root), cfg)
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args)
    start = CLOCK()
    utc = datetime.now(timezone.utc).isoformat()

    def wait(condition):
        deadline = time.monotonic() + 20
        while True:
            root.update()
            if errors:
                raise RuntimeError("Tk callback failed") from errors[0][1]
            if condition():
                root.update_idletasks()
                return CLOCK()
            if time.monotonic() >= deadline:
                raise TimeoutError("Expected GUI transition did not occur")
            time.sleep(.001)

    try:
        for index, app in enumerate((sender, peer)):
            app.root.geometry(f"840x700+{index*860+10}+10")
            name = f"window_{index}"
            password = secrets.token_urlsafe(20)
            app.auth(True)
            app.name.insert(0, name)
            app.password.insert(0, password)
            app.submit.invoke()
            wait(lambda: not app.register)
            app.password.insert(0, password)
            app.submit.invoke()
            wait(lambda: app.user == name)

        for app, other in ((sender, peer), (peer, sender)):
            app.target.insert(0, other.user)
            app.start(False)
            wait(lambda: app.current and not app.loading)

        # Observe the real network calls, forwarding every argument unchanged.
        # The GUI still handles delivery, automatic reads and rendering.
        client = peer.session.client
        original_typing, original_read = client.typing, client.read
        emitted = {}

        def typing(cid, active):
            if active:
                emitted["typing"] = CLOCK()
            return original_typing(cid, active)

        def read(event):
            emitted[event["message_id"]] = CLOCK()
            return original_read(event)

        client.typing, client.read = typing, read

        def record(kind, i, key, displayed):
            sent = emitted.pop(key)
            if sent >= displayed:
                raise RuntimeError("Invalid event ordering")
            if i > 0:
                writer.writerow([environment, run, utc, kind, i, sent-start, displayed-start])

        for i in range(1-WARMUP, COUNT+1):
            peer.compose.insert(0, "x")
            peer.typing()
            displayed = wait(lambda: sender.subtitle["text"] == "Typing…")
            record("typing", i, "typing", displayed)
            peer.compose.delete(0, "end")
            peer.typing()
            wait(lambda: sender.subtitle["text"] == "Private conversation")

        for i in range(1-WARMUP, COUNT+1):
            sender.compose.insert(0, f"Receipt sample {i}")
            sender.send_btn.invoke()
            mid = next(iter(sender.pending))

            def visible():
                row = sender.rows[sender.current].get(mid, {})
                if row.get("status") != "Read":
                    return False
                card = sender.feed.winfo_children()[-1]
                meta, body = card.winfo_children()
                return (meta.winfo_ismapped() and meta["text"].endswith("Read")
                        and body["text"] == f"Receipt sample {i}")

            record("read", i, mid, wait(visible))
    finally:
        sender.close()
        peer.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--environment", choices=["cloud", "local"], required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    root.withdraw()
    try:
        with (args.output / "feedback.csv").open("x", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow("environment run start_utc kind event emitted_ns displayed_ns".split())
            for run in range(1, REPEATS+1):
                with server() as cfg:
                    trial(root, cfg, run, writer, args.environment + " loopback")
                f.flush()
                print("Completed feedback trial", run, flush=True)
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
