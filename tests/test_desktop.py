"""Two real Tk windows and a separate TLS server on a temporary database."""
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import tkinter as tk

import pytest

from client.gui import Desktop
from test_server import config, running


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.getenv("DISPLAY"),
                    reason="Tk requires a display")
def test_desktop(config):
    with running(config) as cfg:
        root = tk.Tk()
        root.withdraw()
        a = Desktop(tk.Toplevel(root), cfg)
        b = Desktop(tk.Toplevel(root), cfg)
        errors = []
        root.report_callback_exception = lambda *args: errors.append(args)
        for index, app in enumerate((a, b)):
            app.root.geometry(f"840x700+{index * 860 + 10}+10")
        password = secrets.token_urlsafe(20)

        def wait(check):
            end = time.monotonic() + 10
            while True:
                root.update()
                assert not errors, errors
                if check():
                    return
                assert time.monotonic() < end, (a.notice["text"], b.notice["text"])
                time.sleep(.01)

        def capture(name):
            directory = os.getenv("LANTALK_CAPTURE")
            if directory:
                root.update()
                subprocess.run(["import", "-window", "root", str(Path(directory) / name)], check=True)

        def login(app, name, register=False):
            if register:
                app.auth(True)
                app.name.insert(0, name)
                app.password.insert(0, password)
                app.submit.invoke()
                wait(lambda: not app.register)
                assert "created" in app.notice["text"]
            else:
                app.name.insert(0, name)
            app.password.insert(0, password)
            app.submit.invoke()
            wait(lambda: app.user == name)

        def start(app, name, group=False):
            app.target.insert(0, name)
            app.start(group)
            wait(lambda: app.current and app.current.startswith("g:" if group else "p:")
                 and not app.loading)

        def exchange(sender, peer, text, state="Read"):
            sender.compose.insert(0, text)
            sender.send_btn.invoke()
            mid = next(iter(sender.pending))
            wait(lambda: sender.rows[sender.current].get(mid, {}).get("status") == state
                 and mid in peer.rows[peer.current])
            assert peer.rows[peer.current][mid]["text"] == text
            assert text in [w["text"] for card in peer.feed.winfo_children()
                            for w in card.winfo_children()]
            return mid

        try:
            login(a, "Mira", True)
            login(b, "Zain", True)
            start(a, "Zain")
            start(b, "Mira")
            private = a.current
            first = exchange(a, b, "Ready to test the lab connection?")
            exchange(b, a, "Yes, I can see your messages.")
            exchange(a, b, "Let's switch to the Networks group.")
            b.compose.insert(0, "On my way")
            b.typing()
            wait(lambda: a.subtitle["text"] == "Typing…")
            capture("private.png")
            b.compose.delete(0, "end")
            b.typing()
            wait(lambda: a.subtitle["text"] != "Typing…")
            start(a, "Networks", True)
            start(b, "Networks", True)
            exchange(a, b, "Can you see this group message?", "Delivered")
            exchange(b, a, "Yes, both clients are connected.", "Delivered")
            capture("group.png")
            b.auth()
            wait(lambda: not b.user)
            a.select(private)
            wait(lambda: not a.loading)
            a.compose.insert(0, "I sent this while you were signed out.")
            a.send_btn.invoke()
            offline = next(iter(a.pending))
            wait(lambda: not a.pending)
            assert a.rows[private][offline]["status"] == "Stored"
            login(b, "Zain")
            wait(lambda: offline in b.rows.get(private, {}))
            assert b.rows[private][offline]["source"] == "offline"
            wait(lambda: a.rows[private][offline]["status"] == "Delivered")
            b.select(private)
            wait(lambda: not b.loading and a.rows[private][offline]["status"] == "Read")
            assert first in b.rows[private] and len(b.rows[private]) == 4
            capture("replay.png")
            a.auth()
            b.auth()
            assert not a.user and not b.user
        finally:
            b.close()
            a.close()
            root.destroy()


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.getenv("DISPLAY"),
                    reason="Tk requires a display")
def test_desktop_rejects_bad_identity_and_login(config):
    with running(config) as cfg:
        root = tk.Tk()
        app = Desktop(root, dict(cfg, tls_server_name="wrong.invalid"))
        try:
            for expected in ("Certificate rejected", "Invalid credentials"):
                app.name.delete(0, "end")
                app.name.insert(0, "NoSuchAccount")
                app.password.insert(0, secrets.token_urlsafe(20))
                app.submit.invoke()
                assert app.session and not app.password.get()
                deadline = time.monotonic() + 10
                while app.session:
                    root.update()
                    assert time.monotonic() < deadline
                    time.sleep(.01)
                assert expected in app.notice["text"]
                assert not app.user
                app.config.update(cfg)
        finally:
            app.close()
