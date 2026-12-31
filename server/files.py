"""File relay state. The caller holds Server.lock and sends the results after releasing it.

offered --FILE_ACCEPT--> active --FILE_END--> sent --FILE_OK--> removed
"""
from collections import deque
from dataclasses import dataclass

from shared.protocol import MAX_FILE, ProtocolError


@dataclass(eq=False)
class Transfer:
    sender: object  # Handlers, not usernames. A new login cannot resume an old transfer.
    receiver: object
    size: int
    state: str = "offered"
    next_index: int = 0
    relayed: int = 0


class FileRelay:
    def __init__(self, sessions):
        self.sessions = sessions
        self.active = {}
        self.ended = deque(maxlen=256)  # Frames already on their way are dropped quietly.

    def offer(self, handler, msg):
        """One transfer per user. Two bulk streams in opposite directions could block each other."""
        tid, peer = msg["transfer_id"], self.sessions.get(msg["recipient"])
        if tid in self.active or tid in self.ended:
            raise ProtocolError("Duplicate transfer ID")
        if msg["size"] > MAX_FILE:
            raise ProtocolError("File too large", 413)
        if peer is None or peer is handler:
            raise ProtocolError("Recipient is not online")
        busy = {user for t in self.active.values() for user in (t.sender, t.receiver)}
        if handler in busy or peer in busy:
            raise ProtocolError("One of you already has a file transfer in progress", 403)
        self.active[tid] = Transfer(handler, peer, msg["size"])
        return [(peer, dict(msg, sender=handler.username))]

    def step(self, handler, msg):
        """Check one frame. Return (handler, message) pairs to send."""
        kind, tid = msg["type"], msg["transfer_id"]
        if kind == "FILE_START":
            return self.offer(handler, msg)
        t = self.active.get(tid)
        if t is None or handler not in (t.sender, t.receiver):
            if kind == "ERROR" or tid in self.ended:
                return []
            raise ProtocolError("Unknown transfer", 403)
        other = t.receiver if handler is t.sender else t.sender
        if kind == "ERROR":
            self.end(tid)
            return [(other, dict(msg, detail=msg["detail"][:200]))]
        problem = self.advance(t, handler, msg)
        if problem:
            self.end(tid)
            failure = dict(type="ERROR", code=400, detail=problem, transfer_id=tid)
            return [(handler, failure), (other, failure)]
        if kind == "FILE_OK" or msg.get("accepted") is False:
            self.end(tid)
        return [(other, msg)]

    def advance(self, t, handler, msg):
        """Move to the next state or describe what was wrong."""
        kind = msg["type"]
        allowed = {"offered": (t.receiver, "FILE_ACCEPT"), "active": (t.sender, "FILE_DATA FILE_END"),
                   "sent": (t.receiver, "FILE_OK")}
        user, kinds = allowed[t.state]
        if handler is not user or kind not in kinds.split():
            return "Unexpected file message"
        if kind == "FILE_ACCEPT":
            t.state = "active"
        elif kind == "FILE_DATA":
            if msg["index"] != t.next_index:
                return "File chunk out of order"
            t.next_index += 1
            t.relayed += len(msg["data"]) // 4 * 3 - msg["data"].count("=")
            if t.relayed > t.size:
                return "More data than the offer declared"
        elif kind == "FILE_END":
            if t.relayed != t.size:
                return "File ended early"
            t.state = "sent"
        return None

    def end(self, tid):
        del self.active[tid]
        self.ended.append(tid)

    def drop(self, handler):
        """A participant disconnected. Tell the other one."""
        results = []
        for tid, t in list(self.active.items()):
            if handler in (t.sender, t.receiver):
                self.end(tid)
                other = t.receiver if handler is t.sender else t.sender
                results.append((other, dict(type="ERROR", code=400, transfer_id=tid,
                                            detail="The other user disconnected")))
        return results
