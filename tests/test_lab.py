"""Routed-lab tools, checked on loopback. The shell scripts need Linux hosts and
are not covered here: see lab/README.md for how they were tested."""
import csv
import json
import ssl
import threading

import pytest

from lab import peer, prepare, report, trial
from lab.settings import LAB, load
from server.main import Server
from shared.tls import connect_tls, load_config

SHORT = {**trial.FULL, "seconds": 2, "file_bytes": 60_000, "file_start_s": 0.5,
         "warmup_s": 1, "drain_s": 5, "file_wait_s": 20, "repeats": 1}


def write_conf(folder, group):
    text = (LAB / "lab.conf").read_text(encoding="utf-8")
    lines = [f"G={group}" if line.startswith("G=") else line for line in text.splitlines()]
    path = folder / "lab.conf"
    # Windows line endings must not end up inside the values.
    path.write_bytes("\r\n".join(lines).encode())
    return path


def test_addresses_follow_group(tmp_path):
    lab = load(write_conf(tmp_path, 7))
    assert lab["server"] == "10.1.7.34"
    assert lab["TLS_NAME"] == "lantalk.lab"


@pytest.mark.parametrize("group", ["", "256", "-1", "x"])
def test_bad_group_rejected(tmp_path, group):
    with pytest.raises(SystemExit, match="group number"):
        load(write_conf(tmp_path, group))


@pytest.fixture
def lab_server(tmp_path):
    """The generated identity on a loopback server, in place of the server VM."""
    lab = load(write_conf(tmp_path, 7))
    out = tmp_path / "out"
    prepare.prepare(lab, out)
    cfg = json.loads((out / "server/server.json").read_text())
    assert cfg["bind_address"] == "10.1.7.34"
    cfg.update(server_address="127.0.0.1", bind_address="127.0.0.1", tcp_port=0,
               database=tmp_path / "lab.db", certificate=out / "server/server.crt",
               private_key=out / "server/server.key")
    with Server(cfg) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()

        def client(name):
            c = load_config(out / "client" / name)
            c.update(server_address="127.0.0.1", tcp_port=server.server_address[1],
                     ca_certificate=out / "client" / c["ca_certificate"].name)
            return c

        yield client
        server.shutdown()
        thread.join()


def test_identity_accepted_and_rejected(lab_server):
    with connect_tls(lab_server("laptop-b.json")) as sock:
        assert sock.version() in ("TLSv1.2", "TLSv1.3")
    for name in ("wrong-ca.json", "wrong-name.json"):
        with pytest.raises(ssl.SSLCertVerificationError):
            connect_tls(lab_server(name))


def test_identity_not_overwritten(tmp_path):
    lab = load(write_conf(tmp_path, 7))
    prepare.prepare(lab, tmp_path / "out")
    with pytest.raises(SystemExit, match="already holds"):
        prepare.prepare(lab, tmp_path / "out")


def test_trial_and_report(lab_server, tmp_path):
    receiver = peer.sign_in(lab_server("laptop-a.json"), peer.RECEIVER, "loopback-test-1")

    def receive():
        try:
            peer.serve(receiver)
        except (OSError, EOFError, ValueError):
            pass

    worker = threading.Thread(target=receive)
    worker.start()
    folder = tmp_path / "results"
    folder.mkdir()
    conditions = ["cap5", "cap5+file"]
    try:
        for name in conditions:
            chat, files = trial.run_one(lab_server("laptop-b.json"), "loopback-test-1", SHORT,
                                        name, 1, name.endswith("+file"))
            assert len(chat) == 20 and not any(row["failed"] for row in chat)
            assert all(float(row["delay_ms"]) > 0 for row in chat)
            assert [f["result"] for f in files] == (["verified"] if name.endswith("+file") else [])
            trial.append(folder / "chat.csv", trial.CHAT_FIELDS, chat)
            if files:
                trial.append(folder / "files.csv", trial.FILE_FIELDS, files)
    finally:
        receiver.close()
        worker.join()
    config = {**SHORT, "environment": "simulated", "quick": True, "conditions": conditions}
    summary = report.summarize(config, report.read(folder / "chat.csv"),
                               report.read(folder / "files.csv"))
    assert [row["failed"] for row in summary] == [0, 0]
    assert float(summary[1]["file_mib_s"]) > 0
    assert trial.finished_runs(folder / "chat.csv") == {(c, 1) for c in conditions}


def test_incomplete_run_is_refused(tmp_path):
    path = tmp_path / "chat.csv"
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, trial.CHAT_FIELDS)
        writer.writeheader()
        writer.writerow(dict(condition="cap5", run=1, tick=0, delay_ms="1.0", failed=0))
    config = {**SHORT, "conditions": ["cap5"]}
    with pytest.raises(SystemExit, match="1 of 20"):
        report.summarize(config, report.read(path), [])
