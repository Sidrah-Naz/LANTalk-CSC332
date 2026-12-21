import base64
from concurrent.futures import ThreadPoolExecutor
import json
import socket

import pytest

from shared.framing import HEADER, MAX_BODY
from shared.protocol import (
    MAX_CHUNK, ProtocolError, decode_message, encode_message, ping_reply,
    receive_message, send_message,
)

PING = dict(type="PING", nonce="p1")
CHAT = dict(type="MSG", message_id="m", conversation_id="c", text="سلام 🌍")
DATA = dict(type="FILE_DATA", transfer_id="t", index=0, data="YQ==")
OFFER = dict(type="FILE_START", transfer_id="t", recipient="b", size=1,
             name="a.txt", sha256="a" * 64)
ANNOUNCE = dict(type="ANNOUNCE", nonce="n", server_address="host",
                tcp_port=1, udp_port=65535)


@pytest.fixture
def pair():
    left, right = socket.socketpair()
    with left, right:
        left.settimeout(2)
        right.settimeout(2)
        yield left, right


@pytest.mark.parametrize("sender,message", [
    ("client", dict(type="REGISTER", username="u", password="sample")),
    ("client", dict(type="LOGIN", username="u", password="sample")),
    ("server", dict(type="REGISTER_OK")),
    ("server", dict(type="LOGIN_OK", session_id="s")),
    ("client", dict(type="LOGOUT")),
    ("server", dict(type="ERROR", code=400, detail="invalid", transfer_id="t")),
    ("client", dict(type="GROUP_JOIN", group_id="g")),
    ("server", dict(type="GROUP_JOINED", group_id="g", conversation_id="c")),
    ("client", dict(type="HISTORY", conversation_id="c", before_id="m")),
    ("server", dict(type="HISTORY_END", conversation_id="c", more=False)),
    ("client", CHAT),
    ("server", dict(CHAT, sender="a", source="offline")),
    ("server", dict(type="STORED", message_id="m", conversation_id="c")),
    ("client", dict(type="DELIVERED", message_id="m", conversation_id="c")),
    ("server", dict(type="READ", message_id="m", conversation_id="c")),
    ("client", dict(type="TYPING", conversation_id="c", active=True)),
    ("client", OFFER),
    ("server", dict(OFFER, sender="a")),
    ("client", dict(type="FILE_ACCEPT", transfer_id="t", accepted=False)),
    ("server", DATA),
    ("client", dict(type="FILE_END", transfer_id="t")),
    ("server", dict(type="FILE_OK", transfer_id="t")),
])
def test_stream_round_trip(pair, sender, message):
    left, right = pair
    send_message(left, message, sender=sender)
    assert receive_message(right, sender=sender) == message


@pytest.mark.parametrize("sender,message", [
    ("client", dict(type="DISCOVER", nonce="n")),
    ("server", ANNOUNCE),
    ("client", dict(type="HEARTBEAT", session_id="s")),
    ("server", dict(type="ONLINE_LIST", users=["a", "b"])),
])
def test_datagram_contract(sender, message):
    body = encode_message(message, sender=sender, transport="udp")
    assert decode_message(body, sender=sender, transport="udp") == message
    with pytest.raises(ProtocolError):
        decode_message(body, sender=sender)


def test_ping_once(pair):
    left, right = pair
    send_message(left, PING, sender="client")
    reply = ping_reply(receive_message(right, sender="client"))
    send_message(right, reply, sender="server")
    pong = receive_message(left, sender="server")
    assert pong == {"type": "PONG", "nonce": "p1"}
    assert ping_reply(pong) is None


def test_fragmented_and_coalesced(pair):
    left, right = pair

    class OneByte:
        def recv(self, size):
            return right.recv(min(size, 1))

    body = encode_message(CHAT, sender="client")
    assert CHAT["text"].encode() in body
    left.sendall((HEADER.pack(len(body)) + body) * 2)
    assert receive_message(OneByte(), sender="client") == CHAT
    assert receive_message(right, sender="client") == CHAT


@pytest.mark.parametrize("body", [
    b'{', b'[]', b'null', b'{}{}', b'\xff', b'{"type":[]}',
    b'{"type":"PING","nonce":"\xc0\x80"}',
    br'{"type":"PING","nonce":"\ud800"}',
    br'{"type":"PING","nonce":"p","n\u006fnce":"p"}',
    b'{"type":"PING","nonce":NaN}', b'{"type":"PING","nonce":Infinity}',
    b'[' * 2000 + b']' * 2000, b'9' * 5000,
])
def test_malformed_stream(pair, body):
    left, right = pair
    left.sendall(HEADER.pack(len(body)) + body)
    with pytest.raises(ProtocolError) as error:
        receive_message(right, sender="client")
    assert error.value.code == 400


@pytest.mark.parametrize("message", [
    {}, {"type": "UNKNOWN"}, {"type": "PING"}, dict(PING, nonce=""),
    dict(PING, nonce="é" * 65), dict(PING, extra=True), dict(CHAT, sender="fake"),
    dict(CHAT, text=None), dict(type="LOGIN_OK", session_id="s"),
    dict(type="TYPING", conversation_id="c", active=1),
    dict(DATA, index=True), dict(DATA, index=-1), dict(DATA, index=1.0),
    dict(DATA, data="!"), dict(DATA, data="YR=="), dict(OFFER, name="../file"),
    dict(OFFER, sha256="x" * 64), dict(OFFER, size=False),
])
def test_invalid_both_directions_of_codec(message):
    with pytest.raises(ProtocolError):
        encode_message(message, sender="client")
    with pytest.raises(ProtocolError):
        decode_message(json.dumps(message).encode(), sender="client")


@pytest.mark.parametrize("message", [
    dict(ANNOUNCE, udp_port=0), dict(ANNOUNCE, tcp_port=65536),
    dict(type="ONLINE_LIST", users=[False]), PING,
])
def test_invalid_datagram(message):
    with pytest.raises(ProtocolError):
        encode_message(message, sender="server", transport="udp")


@pytest.mark.parametrize("wire,error", [
    (b"", EOFError), (b"\0\0", EOFError), (HEADER.pack(5) + b"{}", EOFError),
    (HEADER.pack(0), ProtocolError), (HEADER.pack(MAX_BODY + 1), ProtocolError),
    (HEADER.pack(2**32 - 1), ProtocolError),
])
def test_incomplete_or_invalid_frame(pair, wire, error):
    left, right = pair
    left.sendall(wire)
    left.shutdown(socket.SHUT_WR)
    with pytest.raises(error) as caught:
        receive_message(right, sender="client")
    if error is ProtocolError:
        assert caught.value.code == (400 if wire == HEADER.pack(0) else 413)


def test_byte_budget(pair):
    left, right = pair
    extra = MAX_BODY - len(encode_message(CHAT, sender="client"))
    full = dict(CHAT, text=CHAT["text"] + "x" * extra)
    body = encode_message(full, sender="client")
    assert len(body) == MAX_BODY
    with pytest.raises(ProtocolError) as error:
        send_message(left, dict(full, text=full["text"] + "x"), sender="client")
    assert error.value.code == 413
    with pytest.raises(ProtocolError):
        decode_message(body + b" ", sender="client")
    # Concurrent drain also works with small platform socket buffers.
    with ThreadPoolExecutor() as pool:
        result = pool.submit(receive_message, right, sender="client")
        send_message(left, full, sender="client")
        assert result.result() == full


def test_chunk_budget():
    chunk = dict(DATA, transfer_id="x" * 128,
                 data=base64.b64encode(bytes(MAX_CHUNK)).decode())
    assert len(encode_message(chunk, sender="client")) < MAX_BODY
    chunk["data"] = base64.b64encode(bytes(MAX_CHUNK + 1)).decode()
    with pytest.raises(ProtocolError):
        encode_message(chunk, sender="client")
