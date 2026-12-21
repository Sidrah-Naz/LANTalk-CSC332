"""Length-prefixed bytes for a blocking stream. The caller validates JSON."""
import struct

HEADER = struct.Struct("!I")
MAX_BODY = 65_536


class FrameLengthError(ValueError):
    def __init__(self, size):
        super().__init__("invalid frame length")
        self.size = size


def _check_size(size):
    if not 0 < size <= MAX_BODY:
        raise FrameLengthError(size)


def _read_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            raise EOFError("connection closed before frame completed")
        data.extend(part)
    return bytes(data)


def receive_frame(sock):
    size, = HEADER.unpack(_read_exact(sock, HEADER.size))
    _check_size(size)
    return _read_exact(sock, size)


def send_frame(sock, body: bytes):
    _check_size(len(body))
    sock.sendall(HEADER.pack(len(body)) + body)
