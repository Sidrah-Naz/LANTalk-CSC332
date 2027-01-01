"""First come, first served lock for one socket shared by chat and file threads."""
import threading


class FairLock:
    """A plain Lock lets a busy file loop retake it before a waiting chat thread runs.
    Here each thread takes a numbered ticket, so chat goes out after at most one chunk."""

    def __init__(self):
        self.changed = threading.Condition()
        self.next_ticket = self.serving = 0

    def __enter__(self):
        with self.changed:
            ticket = self.next_ticket
            self.next_ticket += 1
            while ticket != self.serving:
                self.changed.wait()
        return self

    def __exit__(self, *_):
        with self.changed:
            self.serving += 1
            self.changed.notify_all()
