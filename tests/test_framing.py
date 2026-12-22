import socket

import pytest

from shared.framing import receive_frame, send_frame


def test_adjacent_frames():
    left, right = socket.socketpair()
    with left, right:
        right.settimeout(2)
        left.sendall(b"\x00\x00\x00\x02{}\x00\x00\x00\x02[]")
        assert receive_frame(right) == b"{}"
        assert receive_frame(right) == b"[]"


@pytest.mark.parametrize("body", [b"", b"x" * 65537], ids=["empty", "oversized"])
def test_reject_invalid_send(body):
    with socket.socket() as sock, pytest.raises(ValueError):
        send_frame(sock, body)
