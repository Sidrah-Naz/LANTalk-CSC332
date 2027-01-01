"""Find server, contacts and a file transfer in two real Tk windows."""
import os
from pathlib import Path
import subprocess
import sys
import time
import tkinter as tk

import pytest

from client.gui import Desktop
from test_server import PASSWORD, clients, config, live


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.getenv("DISPLAY"),
                    reason="Tk requires a display")
def test_contacts_and_files(live, tmp_path):
    with clients(live, "Mira", "Zain"):
        pass  # creates the accounts
    root = tk.Tk()
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args)
    apps = []
    for index, name in enumerate(("Mira", "Zain")):
        app = Desktop(tk.Toplevel(root), dict(live, downloads=str(tmp_path / name)))
        app.root.geometry(f"840x700+{index * 860}+0")
        apps.append(app)
    a, b = apps

    def wait(check):
        end = time.monotonic() + 15
        while not check():
            root.update()
            assert not errors, errors
            assert time.monotonic() < end, (a.notice["text"], b.notice["text"])
            time.sleep(0.005)
        root.update()

    def capture(name):
        directory = os.getenv("LANTALK_CAPTURE")
        if directory and sys.platform.startswith("linux"):
            subprocess.run(["import", "-window", "root", str(Path(directory) / name)], check=True)

    def press(app, tid, text):
        buttons = app.file_rows[tid][3].winfo_children()
        next(b for b in buttons if b["text"] == text).invoke()

    try:
        a.host.delete(0, "end")
        a.host.insert(0, "192.0.2.1")
        a.find_btn.invoke()
        wait(lambda: "found" in a.notice["text"])
        assert a.host.get() == "127.0.0.1" and a.port.get() == str(live["tcp_port"])
        for app, name in ((a, "Mira"), (b, "Zain")):
            app.name.insert(0, name)
            app.password.insert(0, PASSWORD)
            app.submit.invoke()
        wait(lambda: a.user and b.user and a.online == ["Zain"] and b.online == ["Mira"])
        assert a.file_btn["state"] == "disabled"
        a.contacts.selection_set(0)
        a.contacts.event_generate("<<ListboxSelect>>")
        wait(lambda: a.current == "p:Mira:Zain" and not a.loading)
        wait(lambda: a.file_btn["state"] == "normal")

        source = tmp_path / "Lab notes.pdf"
        source.write_bytes(os.urandom(2_000_000))
        sent = a.session.transfers.offer(source, "Zain")
        wait(lambda: sent.id in b.file_rows and sent.id in a.file_rows and a.file_rows[sent.id][4] == "waiting")
        capture("file-offer.png")
        press(b, sent.id, "Accept")
        wait(lambda: a.file_rows[sent.id][4] == "verified" and b.file_rows[sent.id][4] == "saved")
        assert "100%" in b.file_rows[sent.id][1]["text"]
        assert (tmp_path / "Zain/Lab notes.pdf").read_bytes() == source.read_bytes()
        capture("file-saved.png")

        second = a.session.transfers.offer(source, "Zain")
        wait(lambda: second.id in a.file_rows and second.id in b.file_rows)
        assert sent.id not in a.file_rows  # finished rows make room
        press(b, second.id, "Decline")
        wait(lambda: a.file_rows[second.id][4] == "declined")
        press(a, second.id, "Close")
        assert not a.file_rows
        b.auth()
        wait(lambda: a.online == [])
    finally:
        a.close()
        b.close()
        root.destroy()


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.getenv("DISPLAY"),
                    reason="Tk requires a display")
def test_close_during_discovery_releases_desktop(monkeypatch, config):
    """A still-running UDP lookup must never own the destroyed Tk interpreter."""
    import gc
    import threading
    import weakref
    from client import gui

    entered, released, finished = threading.Event(), threading.Event(), threading.Event()

    def blocked_discovery(_):
        entered.set()
        try:
            assert released.wait(5)
            return None
        finally:
            finished.set()

    monkeypatch.setattr(gui, "discover", blocked_discovery)
    root = tk.Tk()
    app = Desktop(root, config)
    ref = weakref.ref(app)
    try:
        app.find_server()
        assert entered.wait(5)
        app.close()
        del app
        gc.collect()  # collect any UI-only cycles while on the UI thread
        assert ref() is None
    finally:
        released.set()
        assert finished.wait(5)


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.getenv("DISPLAY"),
                    reason="Tk requires a display")
def test_close_is_idempotent(config):
    root = tk.Tk()
    app = Desktop(root, config)
    app.close()
    app.close()  # no stale Tcl callback or destroyed-window error


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.getenv("DISPLAY"),
                    reason="Tk requires a display")
def test_destroyed_bubble_has_no_widget_reference_cycle():
    import weakref
    from client.gui import Bubble

    root = tk.Tk()
    try:
        bubble = Bubble(root, False, "Sender", "A message", 200)
        reference = weakref.ref(bubble)
        bubble.destroy()
        del bubble
        # CPython refcounts can release the widget on the Tk thread without
        # leaving it for cyclic GC triggered later by a network worker.
        if sys.implementation.name == "cpython":
            assert reference() is None
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.getenv("DISPLAY"),
                    reason="Tk requires a display")
@pytest.mark.parametrize("leave", ["logout", "close"])
def test_leave_during_active_file_transfer(live, tmp_path, leave):
    """Closing or signing out during an actual GUI transfer cleans partial files."""
    sender_name, receiver_name = f"sender_{leave}", f"receiver_{leave}"
    with clients(live, sender_name, receiver_name):
        pass
    root = tk.Tk()
    root.withdraw()
    a, b = (Desktop(tk.Toplevel(root), dict(live, downloads=str(tmp_path / name)))
            for name in (sender_name, receiver_name))
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args)

    def wait(check):
        end = time.monotonic() + 15
        while not check():
            root.update()
            assert not errors, errors
            assert time.monotonic() < end, "timed out waiting for transfer"
            time.sleep(.005)

    try:
        for app, name in ((a, sender_name), (b, receiver_name)):
            app.name.insert(0, name)
            app.password.insert(0, PASSWORD)
            app.submit.invoke()
        wait(lambda: a.user and b.user)
        source = tmp_path / "active.bin"
        source.write_bytes(os.urandom(30_000_000))
        sent = a.session.transfers.offer(source, receiver_name)
        wait(lambda: sent.id in b.file_rows)
        receiver = b.session.transfers.items[sent.id]
        buttons = b.file_rows[sent.id][3].winfo_children()
        next(button for button in buttons if button["text"] == "Accept").invoke()
        wait(lambda: 0 < receiver.done < receiver.size)
        if leave == "logout":
            b.auth()
        else:
            b.close()
        # The worker owns only the session, file and plain Python queues.
        wait(lambda: receiver.ended and sent.ended)
        assert receiver.state == "failed"
        assert not list((tmp_path / receiver_name).iterdir())
    finally:
        a.close()
        b.close()
        root.destroy()
