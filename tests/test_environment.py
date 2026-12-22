"""Local environment checks independent of application code."""
import json
import multiprocessing
import os
from pathlib import Path
import socket
import sqlite3
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def echo(listener):
    with listener:
        listener.settimeout(5)
        if listener.type == socket.SOCK_STREAM:
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(5)
                conn.sendall(conn.recv(1))
        else:
            data, peer = listener.recvfrom(16)
            listener.sendto(data, peer)


@pytest.mark.parametrize("kind", [socket.SOCK_STREAM, socket.SOCK_DGRAM])
def test_process_exchange(kind):
    host = json.loads((ROOT / "config/example.json").read_text())["server_address"]
    with socket.socket(type=kind) as listener, socket.socket(type=kind) as client:
        listener.bind((host, int(os.getenv("SMOKE_PORT", "0"))))
        if kind == socket.SOCK_STREAM:
            listener.listen()
        worker = multiprocessing.get_context("spawn").Process(target=echo, args=(listener,))
        worker.start()
        try:
            client.settimeout(5)
            client.connect(listener.getsockname())
            client.sendall(b"x")
            assert client.recv(16) == b"x"
            worker.join(5)
            assert worker.exitcode == 0
        finally:
            if worker.is_alive():
                worker.terminate()
                worker.join()


def test_persistence(tmp_path):
    path = tmp_path / "check.db"
    db = sqlite3.connect(path)
    try:
        db.execute("create table sample(value integer)")
        db.execute("insert into sample values (42)")
        db.commit()
    finally:
        db.close()
    db = sqlite3.connect(path)
    try:
        assert db.execute("select value from sample").fetchone() == (42,)
    finally:
        db.close()


def test_plot(tmp_path):
    from matplotlib.figure import Figure

    figure = Figure()
    figure.subplots().plot([0, 1], [0, 1])
    path = tmp_path / "sample.png"
    figure.savefig(path)
    assert path.read_bytes().startswith(b"\x89PNG")


def test_window():
    import tkinter

    if sys.platform.startswith("linux") and not os.getenv("DISPLAY"):
        pytest.skip("Start a graphical session to check Tk")
    root = tkinter.Tk()
    try:
        root.update()
        assert root.winfo_viewable()
    finally:
        root.destroy()


def test_load_aborts_on_disconnected_recipient():
    from types import SimpleNamespace
    import pytest
    from experiments.load import phase

    clients = [SimpleNamespace(username="sender"), SimpleNamespace(username=None)]
    with pytest.raises(RuntimeError, match="Client 1 disconnected before tick 0"):
        phase(clients, None, 1)
