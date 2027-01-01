"""Bounded canonical PNG avatars carried inside existing authenticated TCP frames."""
import base64
import binascii
import struct
import zlib

MAX_AVATAR = 24 * 1024
MAX_SIDE = 96
SIGNATURE = b"\x89PNG\r\n\x1a\n"


def decode_avatar(value):
    """Return a small normalized PNG or b'' to clear. Reject malformed payloads.

    Restrict the format to RGB/RGBA, 8-bit, non-interlaced PNG, with only the
    critical image chunks. Validate CRC and bounded decoded scanline size before
    storing or forwarding. The GUI can normalize a selected image into this format.
    """
    if not isinstance(value, str) or len(value) > 4 * ((MAX_AVATAR + 2) // 3):
        raise ValueError("Avatar exceeds size limit or is not text")
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("Invalid avatar encoding") from None
    if len(raw) > MAX_AVATAR or base64.b64encode(raw).decode("ascii") != value:
        raise ValueError("Invalid avatar size or encoding")
    if not raw:
        return raw
    if not raw.startswith(SIGNATURE):
        raise ValueError("Expected PNG avatar")
    pos = len(SIGNATURE)
    expected = stride = 0
    parts = []
    ended = False
    while pos + 12 <= len(raw):
        size, kind = struct.unpack_from(">I4s", raw, pos)
        end = pos + 12 + size
        if end > len(raw):
            raise ValueError("Truncated PNG chunk")
        data = raw[pos + 8:pos + 8 + size]
        checksum = struct.unpack_from(">I", raw, end - 4)[0]
        if zlib.crc32(kind + data) != checksum:
            raise ValueError("Invalid PNG checksum")
        if pos == len(SIGNATURE):
            if kind != b"IHDR" or size != 13:
                raise ValueError("Missing PNG header")
            width, height, depth, color, compression, filt, interlace = struct.unpack(">IIBBBBB", data)
            if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE and depth == 8
                    and color in (2, 6) and compression == filt == interlace == 0):
                raise ValueError("Unsupported avatar dimensions or format")
            stride = 1 + width * (3 if color == 2 else 4)
            expected = stride * height
        elif kind == b"IDAT":
            parts.append(data)
        elif kind == b"IEND" and not size and parts:
            ended = True
            pos = end
            break
        else:
            raise ValueError("Unsupported PNG chunk")
        pos = end
    if not ended or pos != len(raw):
        raise ValueError("Invalid PNG termination")
    try:
        inflater = zlib.decompressobj()
        decoded = inflater.decompress(b"".join(parts), expected + 1)
    except zlib.error:
        raise ValueError("Invalid compressed avatar") from None
    if (len(decoded) != expected or not inflater.eof or inflater.unused_data
            or inflater.unconsumed_tail or any(decoded[i] > 4 for i in range(0, expected, stride))):
        raise ValueError("Invalid avatar pixels")
    return raw


def encode_avatar(raw):
    """Return validated wire text for an image (None clears the profile photo)."""
    if raw is not None and (not isinstance(raw, bytes) or len(raw) > MAX_AVATAR):
        raise ValueError("Avatar must be bounded PNG bytes")
    encoded = base64.b64encode(raw or b"").decode("ascii")
    decode_avatar(encoded)
    return encoded
