"""Measure plain TCP throughput, to compare the physical and virtual paths.

On the server VM:  python3 -m lab.linkrate serve
On each laptop:    python -m lab.linkrate "laptop B, Ethernet and R1"

Results are appended to lab/results/linkrate.csv.
"""
import argparse
import csv
from datetime import datetime, timezone
import socket
import time

from lab.settings import LAB, load

PORT, SECONDS, BLOCK = 5052, 5, bytes(65536)


def push(sock):
    end = time.perf_counter() + SECONDS
    while time.perf_counter() < end:
        sock.sendall(BLOCK)
    sock.shutdown(socket.SHUT_WR)


def pull(sock):
    """Mbit/s at the receiver, so data still sitting in buffers is not counted."""
    total, start = 0, time.perf_counter()
    while data := sock.recv(65536):
        total += len(data)
    return total * 8 / (time.perf_counter() - start) / 1e6


def serve(address):
    with socket.create_server((address, PORT)) as listener:
        print("Listening on", address, PORT, "- press Ctrl-C to stop", flush=True)
        while True:
            conn, peer = listener.accept()
            with conn:
                try:
                    if conn.recv(1) == b"U":
                        conn.sendall(f"{pull(conn):.2f}".encode())
                    else:
                        push(conn)
                    print("Measured", peer[0], flush=True)
                except OSError as exc:
                    print("Connection failed:", exc, flush=True)


def measure(server, direction):
    with socket.create_connection((server, PORT), 10) as sock:
        sock.settimeout(60)
        sock.sendall(direction)
        if direction == b"D":
            return pull(sock)
        push(sock)
        return float(sock.recv(64))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", help='"serve", or a description of the path being measured')
    path = parser.parse_args().path
    server = load()["server"]
    if path == "serve":
        try:
            serve(server)
        except KeyboardInterrupt:
            return
    up, down = measure(server, b"U"), measure(server, b"D")
    print(f"{path}: to server {up:.1f} Mbit/s, from server {down:.1f} Mbit/s")
    target = LAB / "results/linkrate.csv"
    target.parent.mkdir(exist_ok=True)
    new = not target.exists()
    with target.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        if new:
            writer.writerow(["utc", "path", "to_server_mbit_s", "from_server_mbit_s"])
        writer.writerow([datetime.now(timezone.utc).isoformat(), path, f"{up:.2f}", f"{down:.2f}"])


if __name__ == "__main__":
    main()
