"""Find the server with a UDP broadcast. The reply is only a hint, TLS proves identity."""
import argparse
import secrets
import socket
import time

from shared.protocol import ProtocolError, decode_message, encode_message
from shared.tls import load_config


def discover(config, attempts=5, wait=1):
    """Return the first ANNOUNCE that echoes our nonce, or None after every attempt."""
    nonce = secrets.token_hex(8)
    request = encode_message(dict(type="DISCOVER", nonce=nonce), sender="client", transport="udp")
    target = (config.get("discovery_address", "255.255.255.255"), config["udp_port"])
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(attempts):
            deadline = time.monotonic() + wait
            try:
                sock.sendto(request, target)
                while (left := deadline - time.monotonic()) > 0:
                    sock.settimeout(left)
                    try:
                        msg = decode_message(sock.recv(2048), sender="server", transport="udp")
                    except ProtocolError:
                        continue
                    if msg["type"] == "ANNOUNCE" and msg["nonce"] == nonce:
                        return msg
            except OSError:  # A timeout, no network yet, or a closed port on Windows.
                time.sleep(max(0, deadline - time.monotonic()))
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config")
    print(discover(load_config(parser.parse_args().config)) or "Nobody answered")
