"""Discovery over real loopback sockets, including lost and wrong replies."""
import json
import socket
import threading
import time

import pytest

from client.discovery import discover
from server.discovery import Responder
from shared.protocol import encode_message

CFG = dict(server_address="127.0.0.1", discovery_address="127.0.0.1", tcp_port=5050, udp_port=0)


def request(nonce="n1"):
    return encode_message(dict(type="DISCOVER", nonce=nonce), sender="client", transport="udp")


def announce(nonce, port=5050):
    return encode_message(dict(type="ANNOUNCE", nonce=nonce, server_address="127.0.0.1",
                               tcp_port=port, udp_port=5051), sender="server", transport="udp")


@pytest.fixture
def responder():
    service = Responder(CFG, 5050)
    thread = threading.Thread(target=service.run)
    thread.start()
    yield service
    service.stopping.set()
    thread.join()
    service.sock.close()


def test_finds_server(responder):
    reply = discover(dict(CFG, udp_port=responder.udp_port))
    assert (reply["server_address"], reply["tcp_port"]) == ("127.0.0.1", 5050)
    assert reply["udp_port"] == responder.udp_port


def test_silent_cases(responder):
    assert responder.reply(request("abc"), "127.0.0.1")["nonce"] == "abc"
    heartbeat = encode_message(dict(type="HEARTBEAT", session_id="s"), sender="client", transport="udp")
    for data in (b"not json", b"\xff\xfe", heartbeat, announce("n1")):
        assert responder.reply(data, "127.0.0.1") is None


def test_router_answers_only_its_network():
    service = Responder(dict(CFG, discovery_network="10.1.5.0/27"), 5050)
    try:
        assert service.reply(request(), "10.1.5.2")
        assert service.reply(request(), "10.1.5.35") is None
    finally:
        service.sock.close()


@pytest.mark.parametrize("first_reply", [None, b"\xff{", announce("wrong", 1)],
                         ids=["lost", "junk", "wrong_nonce"])
def test_retry_after_one_second(first_reply):
    nonces = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as fake:
        fake.bind(("127.0.0.1", 0))
        fake.settimeout(5)

        def serve():
            for attempt in range(2):
                data, client = fake.recvfrom(2048)
                nonces.append(json.loads(data)["nonce"])
                if attempt:
                    fake.sendto(announce(nonces[-1]), client)
                elif first_reply:
                    fake.sendto(first_reply, client)

        thread = threading.Thread(target=serve)
        thread.start()
        start = time.monotonic()
        reply = discover(dict(CFG, udp_port=fake.getsockname()[1]))
        elapsed = time.monotonic() - start
        thread.join()
    assert reply["tcp_port"] == 5050 and 0.9 <= elapsed < 3
    assert len(nonces) == 2 and nonces[0] == nonces[1]


def test_nobody_answers():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as silent:
        silent.bind(("127.0.0.1", 0))
        cfg = dict(CFG, udp_port=silent.getsockname()[1])
        assert discover(cfg, attempts=2, wait=0.1) is None
