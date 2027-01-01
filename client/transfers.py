"""File transfers. Each file has one worker thread and one inbox.

The network receiver and the Tk buttons only put items in the inbox, so neither
waits for the disk or the network. The window reads state, done and detail.
"""
import base64
import hashlib
import os
from pathlib import Path
import queue
import secrets
import tempfile
import threading

from shared.protocol import MAX_CHUNK, MAX_FILE, ProtocolError
from shared.tls import ROOT

RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{d}{n}" for d in ("COM", "LPT") for n in range(1, 10))}
ENDED = ("saved", "verified", "declined", "cancelled", "failed")


class Stopped(Exception):
    """Leave the worker early. tell_peer is false if the peer or server ended it."""

    def __init__(self, state, detail, tell_peer):
        super().__init__(detail)
        self.state, self.tell_peer = state, tell_peer


def safe_name(name):
    """The codec already rejects paths. Remove what Windows cannot store or would hide."""
    name = "".join("_" if c in '<>:"/\\|?*' or not c.isprintable() else c for c in name)
    name = name.rstrip(". ") or "file"
    return "_" + name if name.split(".")[0].strip().upper() in RESERVED else name


def publish(temporary, folder, name):
    """Give a verified file its final name without replacing an existing file."""
    stem, suffix = Path(name).stem, Path(name).suffix
    number = 0
    while True:
        target = folder / (f"{stem} ({number}){suffix}" if number else name)
        try:
            target.open("x").close()  # Fails if the name is taken, so this reserves it.
        except FileExistsError:
            number += 1
            continue
        try:
            os.replace(temporary, target)
        except OSError:
            target.unlink(missing_ok=True)
            raise
        return target


class Transfer:
    def __init__(self, client, folder, incoming, peer, name, size=0, sha256=None,
                 transfer_id=None, path=None):
        self.client, self.folder, self.incoming = client, folder, incoming
        self.peer, self.size, self.sha256 = peer, size, sha256
        self.name = safe_name(name) if incoming else name
        self.id = transfer_id or secrets.token_hex(16)
        self.path = path
        self.done = 0
        self.detail = ""
        self.state = "offered" if incoming else "preparing"
        self.offered = incoming  # Has the server heard of this transfer?
        self.inbox = queue.Queue()

    def start(self):
        # Python waits for a receiving worker at exit, so it can delete its partial file.
        threading.Thread(target=self.run, daemon=not self.incoming).start()

    @property
    def ended(self):
        return self.state in ENDED

    def send(self, kind, **fields):
        self.client.send(kind, transfer_id=self.id, **fields)

    def next(self, *expected, wait=True):
        """Take one inbox item. Return None if wait is false and there is none."""
        try:
            item = self.inbox.get(block=wait)
        except queue.Empty:
            return None
        kind = item["type"]
        if kind == "ERROR":
            raise Stopped("failed", item["detail"], False)
        if kind == "CANCEL":
            raise Stopped("cancelled", "Cancelled", True)
        if kind == "CLOSED":
            raise Stopped("failed", "Connection closed", False)
        if kind not in expected:
            raise ProtocolError("Unexpected file message")
        return item

    def run(self):
        try:
            state, detail = self.receive_file() if self.incoming else self.send_file()
        except Stopped as stop:
            state, detail = stop.state, str(stop)
            self.tell_peer(stop.tell_peer, "The other user cancelled the transfer")
        except ProtocolError as exc:
            state, detail = "failed", str(exc)
            self.tell_peer(True, detail)
        except OSError as exc:
            state, detail = "failed", exc.strerror or "File or connection error"
            self.tell_peer(True, "The other user had a file error")
        self.detail = detail
        self.state = state  # Set last. The window reads detail once the state has ended.

    def tell_peer(self, needed, detail):
        if needed and self.offered:
            try:
                self.send("ERROR", code=400, detail=detail)
            except OSError:
                pass  # The server reports the disconnection instead.

    def send_file(self):
        with open(self.path, "rb") as file:
            digest = hashlib.sha256()
            while chunk := file.read(1024 * 1024):
                digest.update(chunk)
                self.size += len(chunk)
                if self.size > MAX_FILE:
                    raise ProtocolError(f"Files are limited to {MAX_FILE // 2**20} MiB", 413)
                self.next(wait=False)
            file.seek(0)
            self.state = "waiting"
            self.offered = True
            self.send("FILE_START", recipient=self.peer, name=self.name, size=self.size,
                      sha256=digest.hexdigest())
            if not self.next("FILE_ACCEPT")["accepted"]:
                return "declined", f"{self.peer} declined the file"
            self.state = "active"
            index = 0
            while self.done < self.size:
                self.next(wait=False)
                chunk = file.read(min(MAX_CHUNK, self.size - self.done))
                if not chunk:
                    raise ProtocolError("The file changed while it was being sent")
                self.send("FILE_DATA", index=index, data=base64.b64encode(chunk).decode("ascii"))
                index += 1
                self.done += len(chunk)
        self.send("FILE_END")
        self.state = "checking"
        self.next("FILE_OK")
        return "verified", f"{self.peer} received it and the SHA-256 matches"

    def receive_file(self):
        if self.next("ACCEPT", "DECLINE")["type"] == "DECLINE":
            self.send("FILE_ACCEPT", accepted=False)
            return "declined", "You declined the file"
        self.folder.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=self.folder, prefix=".lantalk-", suffix=".part")
        try:
            with open(handle, "wb") as file:
                self.state = "active"
                self.send("FILE_ACCEPT", accepted=True)
                digest = hashlib.sha256()
                index = 0
                while (item := self.next("FILE_DATA", "FILE_END"))["type"] == "FILE_DATA":
                    chunk = base64.b64decode(item["data"])
                    if item["index"] != index or self.done + len(chunk) > self.size:
                        raise ProtocolError("File chunk out of order or too long")
                    file.write(chunk)
                    digest.update(chunk)
                    index += 1
                    self.done += len(chunk)
            if self.done != self.size or digest.hexdigest() != self.sha256:
                raise ProtocolError("The size or SHA-256 does not match, file discarded")
            self.path = publish(temporary, self.folder, self.name)
        finally:
            Path(temporary).unlink(missing_ok=True)  # Already renamed after success.
        try:
            self.send("FILE_OK")
        except OSError:
            pass  # The saved file is complete even if the sender never hears about it.
        return "saved", f"SHA-256 matches. Saved to {self.path}"


class Transfers:
    """Every transfer of one signed-in session, newest last."""

    def __init__(self, client, folder=None):
        self.client, self.folder = client, Path(folder or ROOT / "downloads")
        self.items = {}
        self.lock = threading.Lock()
        self.closed = False

    def add(self, item):
        """List it before it starts, so a fast reply always finds it."""
        with self.lock:
            if self.closed:
                return
            self.items[item.id] = item
            item.start()

    @property
    def busy(self):
        return any(not t.ended for t in list(self.items.values()))

    def offer(self, path, recipient):
        item = Transfer(self.client, self.folder, False, recipient, Path(path).name, path=path)
        self.add(item)
        return item

    def handle(self, event):
        """Called by the network receiver for FILE_* and transfer errors."""
        tid = event["transfer_id"]
        item = self.items.get(tid)
        if item and not item.ended:
            item.inbox.put(event)
        elif event["type"] == "FILE_START":
            self.add(Transfer(self.client, self.folder, True, event["sender"], event["name"],
                              event["size"], event["sha256"], tid))

    def tell(self, tid, choice):
        """choice is ACCEPT, DECLINE or CANCEL."""
        self.items[tid].inbox.put(dict(type=choice))

    def close(self):
        with self.lock:
            self.closed = True
            for item in self.items.values():
                item.inbox.put(dict(type="CLOSED"))
