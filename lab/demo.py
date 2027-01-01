"""One short session for the packet captures: sign in, two messages, a small file.

    python -m lab.demo lab/out/client/laptop-b.json

lab.peer must be running. The printed UTC times match these actions to the
encrypted packets in Wireshark. No message text or password is printed.
"""
import argparse
from datetime import datetime, timezone
import getpass
import secrets
import threading
import time

from lab.peer import SENDER, sign_in
from lab.trial import FULL, Trial
from shared.tls import load_config

SMALL = {**FULL, "file_bytes": 200_000, "file_start_s": 0}


def say(text):
    print(f"{datetime.now(timezone.utc):%H:%M:%S.%f} UTC  {text}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("config")
    parser.add_argument("--password", help="asked for if left out")
    args = parser.parse_args()
    password = args.password or getpass.getpass("Password for the test accounts: ")
    say("TCP connection, TLS handshake and sign-in start")
    client = sign_in(load_config(args.config), SENDER, password)
    say("Signed in")
    trial = Trial(client, SMALL, True)
    threading.Thread(target=trial.read, daemon=True).start()
    for number in (1, 2):
        say(f"Message {number} sent (128 characters)")
        mid = secrets.token_hex(16)
        trial.rows[mid] = {}    # Known before sending, so the receipt cannot be missed.
        client.message(trial.chat, "x" * 128, mid)
        deadline = time.monotonic() + 10
        while "delivered" not in trial.rows[mid]:
            if time.monotonic() > deadline:
                raise SystemExit("No receipt. Is lab.peer running?")
            time.sleep(0.01)
        say(f"Message {number} delivered")
        time.sleep(1)
    say(f"File offer sent ({SMALL['file_bytes']} bytes)")
    trial.send_file(time.perf_counter())
    trial.finished.wait(30)
    say(f"File {trial.file['result']}")
    time.sleep(1)
    trial.closing = True
    client.logout()
    say("Signed out, TCP connection closes")


if __name__ == "__main__":
    main()
