"""Wire validation only. Session permissions belong to the connection owner."""
import base64
from datetime import datetime
import json
import re

from .avatar import decode_avatar
from .framing import MAX_BODY, FrameLengthError, receive_frame, send_frame

MAX_CHUNK = 24 * 1024
MAX_FILE = 100 * 1024 * 1024
TYPING_SECONDS = 3


class ProtocolError(ValueError):
    """A safe, fixed diagnostic, without peer-supplied values."""

    def __init__(self, reason, code=400):
        super().__init__(reason)
        self.code = code


# Required fields by origin. The transport selects a separate vocabulary.
BOTH = {
    "ERROR": "code detail",
    "DELIVERED": "conversation_id message_id",
    "READ": "conversation_id message_id",
    "TYPING": "conversation_id active",
    "PING": "nonce",
    "PONG": "nonce",
    "FILE_ACCEPT": "transfer_id accepted",
    "FILE_DATA": "transfer_id index data",
    "FILE_END": "transfer_id",
    "FILE_OK": "transfer_id",
}
OFFER = "transfer_id recipient name size sha256"
CLIENT = {
    **BOTH,
    "REGISTER": "username password",
    "LOGIN": "username password",
    "LOGOUT": "",
    "GROUP_JOIN": "group_id",
    "HISTORY": "conversation_id",
    "MSG": "conversation_id message_id text",
    "FILE_START": OFFER,
    "SET_AVATAR": "avatar",
    "GET_AVATAR": "username",
}
SERVER = {
    **BOTH,
    "REGISTER_OK": "",
    "LOGIN_OK": "session_id",
    "GROUP_JOINED": "group_id conversation_id",
    "HISTORY_END": "conversation_id more",
    "STORED": "conversation_id message_id",
    "MSG": "conversation_id message_id text sender source",
    "FILE_START": OFFER + " sender",
    "AVATAR": "username avatar",
}
SCHEMAS = {
    ("tcp", "client"): CLIENT,
    ("tcp", "server"): SERVER,
    ("udp", "client"): {"DISCOVER": "nonce", "HEARTBEAT": "session_id"},
    ("udp", "server"): {
        "ANNOUNCE": "nonce server_address tcp_port udp_port",
        "ONLINE_LIST": "users",
    },
}
OPTIONAL = {"HISTORY": {"before_id"}, "ERROR": {"transfer_id"}}


def _valid(field, value):
    if field == "avatar":
        decode_avatar(value)
        return True
    if field in ("more", "active", "accepted"):
        return type(value) is bool
    if field in ("size", "index"):
        return type(value) is int and value >= 0
    if field in ("tcp_port", "udp_port"):
        return type(value) is int and 1 <= value <= 65535
    if field == "code":
        return type(value) is int and value in (400, 401, 403, 413)
    if field == "users":
        return isinstance(value, list) and all(_valid("username", u) for u in value)
    if not isinstance(value, str) or not value:
        return False
    length = len(value.encode("utf-8"))
    if field == "created_at":
        return value.endswith("+00:00") and datetime.fromisoformat(value).isoformat() == value
    if field == "source":
        return value in ("live", "offline", "history")
    if field == "sha256":
        return bool(re.fullmatch("[0-9a-f]{64}", value))
    if field == "data":
        raw = base64.b64decode(value, validate=True)
        return len(raw) <= MAX_CHUNK and base64.b64encode(raw).decode("ascii") == value
    if field == "name" and (value in (".", "..") or re.search(r"[/\\:\x00-\x1f]", value)):
        return False
    return field in ("text", "password", "detail") or length <= 128


def validate(message, *, sender, transport="tcp"):
    """Use the actual peer role, never a role supplied inside the message."""
    schema = SCHEMAS.get((transport, sender))
    if schema is None or not isinstance(message, dict):
        raise ProtocolError("Invalid envelope")
    kind = message.get("type")
    if not isinstance(kind, str) or kind not in schema:
        raise ProtocolError("Unsupported message type or direction")
    required = set(schema[kind].split())
    fields = message.keys() - {"type"}
    optional = OPTIONAL.get(kind, set())
    if sender == "server" and kind in ("MSG", "STORED"):
        optional = {"created_at"}
    if sender == "server" and kind == "DELIVERED":
        optional = {"recipient"}
    if not required <= fields <= required | optional:
        raise ProtocolError("Missing or unexpected fields")
    try:
        valid = all(_valid(key, message[key]) for key in fields)
    except ValueError:  # Invalid Base64 or an unpaired Unicode surrogate
        valid = False
    if not valid:
        raise ProtocolError("Invalid field value")


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ProtocolError("Duplicate JSON key")
    return obj


def _reject_number(token):
    # The vocabulary uses integers only, never floats, NaN or infinity.
    raise ProtocolError("Unsupported number")


def encode_message(message, *, sender, transport="tcp"):
    validate(message, sender=sender, transport=transport)
    try:
        body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    except ValueError:
        raise ProtocolError("Invalid JSON value") from None
    if len(body) > MAX_BODY:
        raise ProtocolError("Body too large", 413)
    return body


def decode_message(body, *, sender, transport="tcp"):
    if not isinstance(body, bytes):
        raise ProtocolError("Expected bytes")
    if len(body) > MAX_BODY:
        raise ProtocolError("Body too large", 413)
    try:
        message = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object,
                             parse_constant=_reject_number, parse_float=_reject_number)
    except ProtocolError:
        raise
    except (ValueError, RecursionError):
        raise ProtocolError("Malformed JSON or UTF-8") from None
    validate(message, sender=sender, transport=transport)
    return message


def send_message(sock, message, *, sender):
    send_frame(sock, encode_message(message, sender=sender))


def receive_message(sock, *, sender):
    try:
        body = receive_frame(sock)
    except FrameLengthError as error:
        code = 413 if error.size > MAX_BODY else 400
        raise ProtocolError("Invalid frame length", code) from error
    return decode_message(body, sender=sender)


def ping_reply(message):
    """For validated messages on authenticated connections only."""
    if message["type"] == "PING":
        return {"type": "PONG", "nonce": message["nonce"]}
    return None
