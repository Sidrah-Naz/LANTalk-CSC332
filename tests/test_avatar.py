"""Wire bounds, owner-only profile changes and persisted TLS avatar retrieval."""
import base64
from contextlib import closing
import sqlite3
import struct
import zlib

import pytest

from client.network import Client
from server.accounts import initialize, connect
from shared.avatar import SIGNATURE, MAX_AVATAR, decode_avatar, encode_avatar
from shared.protocol import ProtocolError, encode_message, decode_message, receive_message
from shared.framing import HEADER, MAX_BODY
from shared.tls import connect_tls
from test_server import config, running, live, ask, enroll, auth, PASSWORD, ping  # noqa: F401


def chunk(kind, value):
    return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value))


def png(width=32, height=32, pixels=None):
    if pixels is None:
        pixels = (b"\0" + b"\x11\x66\xff" * width) * height
    return (SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def test_avatar_wire_contract():
    avatar = encode_avatar(png())
    assert decode_avatar(avatar) == png()
    assert encode_avatar(None) == ""
    assert decode_avatar("") == b""
    cases = [("client", {"type": "SET_AVATAR", "avatar": avatar}),
             ("client", {"type": "GET_AVATAR", "username": "alice"}),
             ("server", {"type": "AVATAR", "username": "alice", "avatar": avatar})]
    for role, event in cases:
        body = encode_message(event, sender=role)
        assert len(body) <= MAX_BODY
        assert decode_message(body, sender=role) == event
        with pytest.raises(ProtocolError):
            encode_message(event, sender=role, transport="udp")
        with pytest.raises(ProtocolError):
            encode_message(event, sender="client" if role == "server" else "server")


@pytest.mark.parametrize("raw", [b"not png", png(97, 1), png(2, 2, b"\0" * 10000),
                                png(2, 2, b"\x06" * 14), png()[:-1], png() + b"x",
                                png()[:-1] + bytes([png()[-1] ^ 1]), b"x" * (MAX_AVATAR + 1)],
                         ids=["not-png", "oversize-dimensions", "inflate-limit", "filter",
                              "truncated", "trailing", "crc", "size-limit"])
def test_reject_malformed_images(raw):
    with pytest.raises(ProtocolError):
        encode_message(dict(type="SET_AVATAR", avatar=base64.b64encode(raw).decode("ascii")), sender="client")


@pytest.mark.parametrize("event", [dict(type="SET_AVATAR"), dict(type="GET_AVATAR"),
                                  dict(type="SET_AVATAR", avatar="!"),
                                  dict(type="SET_AVATAR", avatar="", username="victim"),
                                  dict(type="GET_AVATAR", username="")])
def test_avatar_schema(event):
    with pytest.raises(ProtocolError):
        encode_message(event, sender="client")


def test_avatar_migration_preserves_existing_accounts(tmp_path):
    dbpath = tmp_path / "old.db"
    with closing(sqlite3.connect(dbpath)) as db:
        db.execute("CREATE TABLE accounts(username TEXT PRIMARY KEY NOT NULL, salt BLOB NOT NULL, "
                   "iterations INTEGER NOT NULL, digest BLOB NOT NULL)")
        db.execute("INSERT INTO accounts VALUES(?,?,?,?)", ("legacy", b"x" * 16, 1, b"x" * 32))
        db.commit()
    initialize(dbpath)
    initialize(dbpath)
    with closing(connect(dbpath)) as db:
        assert db.execute("SELECT username FROM accounts").fetchall() == [("legacy",)]
        assert db.execute("SELECT * FROM avatars").fetchall() == []


def test_avatar_tls_owner_persistence(config):
    image = png()
    encoded = encode_avatar(image)
    with running(config) as cfg, connect_tls(cfg) as anonymous:
        assert ask(anonymous, "GET_AVATAR", username="avataruser")["code"] == 401
        assert ask(anonymous, "SET_AVATAR", avatar=encoded)["code"] == 401
        with connect_tls(cfg) as alice, connect_tls(cfg) as bob:
            enroll(alice, "avataruser")
            enroll(bob, "avatarfriend")
            assert ask(bob, "GET_AVATAR", username="avataruser") == dict(type="AVATAR", username="avataruser", avatar="")
            assert ask(alice, "SET_AVATAR", avatar=encoded) == dict(type="AVATAR", username="avataruser", avatar=encoded)
            assert ask(bob, "GET_AVATAR", username="avataruser")["avatar"] == encoded
            assert ask(bob, "SET_AVATAR", avatar=encode_avatar(png(3, 3)))["username"] == "avatarfriend"
            assert ask(bob, "GET_AVATAR", username="avataruser")["avatar"] == encoded
            # Spoofed owner field is rejected at the wire boundary, closing only bad socket.
            import json
            with connect_tls(cfg) as bad:
                enroll(bad, "avatarspoof")
                body = json.dumps(dict(type="SET_AVATAR", username="avataruser", avatar="")).encode()
                bad.sendall(HEADER.pack(len(body)) + body)
                assert receive_message(bad, sender="server")["code"] == 400
                assert bad.recv(1) == b""
            ping(alice)
            assert ask(bob, "GET_AVATAR", username="avataruser")["avatar"] == encoded
    with running(config) as cfg:
        alice = Client(cfg)
        bob = Client(cfg)
        try:
            assert alice.login("avataruser", PASSWORD)["type"] == "LOGIN_OK"
            assert bob.login("avatarfriend", PASSWORD)["type"] == "LOGIN_OK"
            bob.get_avatar("avataruser")
            assert bob.receive() == dict(type="AVATAR", username="avataruser", avatar=encoded)
            alice.set_avatar(None)
            assert alice.receive()["avatar"] == ""
            bob.get_avatar("avataruser")
            assert bob.receive()["avatar"] == ""
        finally:
            alice.close()
            bob.close()
