"""Heartbeat every five seconds. Each reply is a complete list of online users."""
import re
import socket
import time

from shared.protocol import ProtocolError, decode_message, encode_message

HEARTBEAT_SECONDS = 5
MISSES = 3


def run(server, session_id, publish, stopped, interval=HEARTBEAT_SECONDS):
    """server is (address of the TLS peer, UDP port). Runs in its own thread."""
    beat = encode_message(dict(type="HEARTBEAT", session_id=session_id),
                          sender="client", transport="udp")
    missed = 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect(server)  # The system now discards datagrams from other addresses.
        while not stopped.is_set():
            answered = False
            deadline = time.monotonic() + interval
            try:
                sock.send(beat)
                while (left := deadline - time.monotonic()) > 0:
                    sock.settimeout(left)
                    try:
                        reply = decode_message(sock.recv(65535), sender="server", transport="udp")
                    except ProtocolError:
                        continue
                    if reply["type"] == "ONLINE_LIST" and not stopped.is_set():
                        answered = True
                        users = [u for u in reply["users"] if re.fullmatch("[A-Za-z0-9_]{3,32}", u)]
                        publish(dict(type="ONLINE_LIST", users=users))
            except OSError:  # A timeout, or the port is unreachable. Wait out this interval.
                stopped.wait(max(0, deadline - time.monotonic()))
            missed = 0 if answered else missed + 1
            if missed == MISSES:
                publish(dict(type="PRESENCE_LOST"))
