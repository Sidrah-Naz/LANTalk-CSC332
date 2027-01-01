"""Scripted receiver for the network tests. Run on laptop A and leave it open:

    python -m lab.peer lab/out/client/laptop-a.json

It acknowledges every message at once and accepts files. A file is confirmed
only when its size and SHA-256 digest match the offer. Nothing is stored.
"""
import argparse
import base64
import getpass
import hashlib
import time

from client.network import Client
from shared.tls import load_config

RECEIVER, SENDER = "lab_a", "lab_b"


def sign_in(config, name, password):
    """Register on first use, then log in. Waits for a previous session to end."""
    for _ in range(10):
        client = Client(config)
        client.register(name, password)      # Refused harmlessly if it exists.
        reply = client.login(name, password)
        if reply["type"] == "LOGIN_OK":
            return client
        client.close()
        if reply["code"] != 403:
            raise SystemExit(f"Sign-in failed: {reply['detail']}")
        time.sleep(1)
    raise SystemExit(f"{name} is still signed in somewhere else.")


def serve(client):
    files = {}
    while True:
        event = client.receive()
        kind, tid = event["type"], event.get("transfer_id")
        if kind == "MSG":
            client.delivered(event)
        elif kind == "FILE_START":
            files[tid] = dict(offer=event, digest=hashlib.sha256(), size=0, next=0)
            client.send("FILE_ACCEPT", transfer_id=tid, accepted=True)
        elif kind == "FILE_DATA" and tid in files:
            state = files[tid]
            if event["index"] != state["next"]:
                print("Chunk out of order")
                state["digest"].update(b"out of order")   # Can no longer verify.
            raw = base64.b64decode(event["data"])
            state["digest"].update(raw)
            state["size"] += len(raw)
            state["next"] += 1
        elif kind == "FILE_END" and tid in files:
            state = files.pop(tid)
            offer = state["offer"]
            if state["size"] == offer["size"] and state["digest"].hexdigest() == offer["sha256"]:
                print("Verified", offer["name"], state["size"], "bytes", flush=True)
                client.send("FILE_OK", transfer_id=tid)
            else:
                print("Rejected", offer["name"], flush=True)
                client.send("ERROR", code=400, detail="Verification failed", transfer_id=tid)
        elif kind == "ERROR":
            print("Server reported:", event["detail"], flush=True)
            files.pop(tid, None)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("config")
    parser.add_argument("--password", help="asked for if left out")
    args = parser.parse_args()
    config = load_config(args.config)
    password = args.password or getpass.getpass("Password for the test accounts: ")
    try:
        while True:
            try:
                client = sign_in(config, RECEIVER, password)
                print("Ready as", RECEIVER, "- press Ctrl-C to stop", flush=True)
                serve(client)
            except (OSError, EOFError) as exc:
                print("Connection lost, signing in again:", exc, flush=True)
                time.sleep(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
