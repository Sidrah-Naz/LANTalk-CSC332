"""Let one thread read a TLS connection while another writes to it.

One TLS connection keeps one internal state, and two threads must not use it at
the same moment. Every call here holds a lock but never waits inside it. Waiting
for the network happens outside, so a quiet reader cannot hold up a writer.
"""
import select
import ssl
import threading


class SafeSSLSocket(ssl.SSLSocket):
    ready = closing = False
    limit = None  # seconds to wait for the network, None for no limit

    def __new__(cls, *args, **kwargs):
        sock = super().__new__(cls, *args, **kwargs)
        sock.tls_lock = threading.Lock()
        return sock

    def do_handshake(self, *args, **kwargs):
        super().do_handshake(*args, **kwargs)  # Only one thread uses it this early.
        self.limit = self.gettimeout()
        self.ready = True
        super().settimeout(0)

    def settimeout(self, seconds):
        if self.ready:
            self.limit = seconds
        else:
            super().settimeout(seconds)

    def _attempt(self, action, *args):
        """Try without waiting. If TLS needs the network, wait unlocked and try again."""
        while True:
            with self.tls_lock:
                if self.closing or self.fileno() < 0:
                    raise OSError("Connection closed")
                try:
                    return action(*args)
                except ssl.SSLWantReadError:
                    waiting = [self], []
                except ssl.SSLWantWriteError:
                    waiting = [], [self]
            try:
                ready = select.select(*waiting, [], self.limit)
            except ValueError:  # Closed by another thread just now.
                raise OSError("Connection closed") from None
            if not any(ready):
                raise TimeoutError("The network did not respond in time")

    def recv(self, size=1024, flags=0):
        return self._attempt(super().recv, size, flags)

    def sendall(self, data, flags=0):
        # The caller's send lock keeps two messages from mixing.
        rest = memoryview(data)
        while rest:
            rest = rest[self._attempt(super().send, rest, flags):]

    def shutdown(self, how):
        with self.tls_lock:
            self.closing = True
            super().shutdown(how)
