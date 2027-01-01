"""Create the routed TLS identity and all config files. Run on the server VM:

    python3 -m lab.prepare

lab/out/server stays on the VM. lab/out/client goes to both laptops.
"""
import json
from pathlib import Path
import subprocess
import tempfile

from lab.settings import LAB, load

DAYS = "60"
KEY = ("req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes")


def openssl(*args):
    done = subprocess.run(["openssl", *map(str, args)], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"openssl failed: {done.stderr}")


def make_ca(certificate, key, name):
    openssl(*KEY, "-x509", "-days", DAYS, "-subj", f"/CN={name}",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            "-keyout", key, "-out", certificate)


def prepare(lab, out):
    server, client = out / "server", out / "client"
    if server.exists() or client.exists():
        raise SystemExit(f"{out} already holds an identity. Move it away first to make a new one.")
    server.mkdir(mode=0o700, parents=True)
    client.mkdir()
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        # The CA key is deleted with this folder, so nobody can sign another server.
        make_ca(client / "ca.crt", temp / "ca.key", "LANTalk Lab CA")
        # A CA that did not sign the server, for the rejection test.
        make_ca(client / "wrong-ca.crt", temp / "wrong.key", "Untrusted Test CA")
        openssl(*KEY, "-subj", f"/CN={lab['TLS_NAME']}", "-keyout", server / "server.key",
                "-out", temp / "server.csr")
        (temp / "ext").write_text(
            "basicConstraints=critical,CA:FALSE\n"
            "keyUsage=critical,digitalSignature\n"
            "extendedKeyUsage=serverAuth\n"
            f"subjectAltName=DNS:{lab['TLS_NAME']},IP:{lab['server']}\n", encoding="ascii")
        openssl("x509", "-req", "-in", temp / "server.csr", "-CA", client / "ca.crt",
                "-CAkey", temp / "ca.key", "-set_serial", "2", "-days", DAYS,
                "-extfile", temp / "ext", "-out", server / "server.crt")
    (server / "server.key").chmod(0o600)

    common = dict(server_address=lab["server"], tcp_port=int(lab["TCP_PORT"]),
                  udp_port=int(lab["UDP_PORT"]), tls_server_name=lab["TLS_NAME"])

    def write(path, **extra):
        path.write_text(json.dumps({**common, **extra}, indent=2) + "\n", encoding="utf-8")

    # Paths are relative to the repository root, as shared/tls.py expects.
    write(server / "server.json", bind_address=lab["server"], database="data/lab.sqlite3",
          certificate="lab/out/server/server.crt", private_key="lab/out/server/server.key")
    trusted = dict(ca_certificate="lab/out/client/ca.crt")
    # Each LAN has its own broadcast address, so the laptops differ in one line.
    write(client / "laptop-a.json", **trusted, discovery_address=f"{lab['net']}.47")
    write(client / "laptop-b.json", **trusted, discovery_address=f"{lab['net']}.31")
    write(client / "wrong-ca.json", ca_certificate="lab/out/client/wrong-ca.crt")
    write(client / "wrong-name.json", **{**trusted, "tls_server_name": "other.lab"})


def main():
    lab = load()
    prepare(lab, LAB / "out")
    print(f"Certificate valid for {lab['TLS_NAME']} and {lab['server']}, {DAYS} days.")
    print("Copy lab/out/client to both laptops. Never copy lab/out/server.")


if __name__ == "__main__":
    main()
