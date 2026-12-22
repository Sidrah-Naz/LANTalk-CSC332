"""Generate a fresh local test CA and a localhost server certificate."""
import argparse
from pathlib import Path
import subprocess
import tempfile


def generate(directory):
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)

    def openssl(*args):
        subprocess.run(["openssl", *args], cwd=directory, check=True,
                       stderr=subprocess.PIPE)

    with tempfile.TemporaryDirectory() as temp:
        key = Path(temp) / "ca.key"
        req = ("req", "-new", "-newkey", "ec", "-pkeyopt",
               "ec_paramgen_curve:P-256", "-nodes")
        openssl(*req, "-x509", "-days", "30", "-subj", "/CN=LANTalk Dev CA",
                "-addext", "basicConstraints=critical,CA:TRUE",
                "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                "-keyout", key, "-out", "ca.crt")
        csr = Path(temp) / "server.csr"
        openssl(*req, "-subj", "/CN=localhost", "-keyout", "server.key", "-out", csr)
        ext = Path(temp) / "extensions"
        ext.write_text("basicConstraints=critical,CA:FALSE\n"
                       "keyUsage=critical,digitalSignature\n"
                       "extendedKeyUsage=serverAuth\n"
                       "subjectAltName=DNS:localhost\n", encoding="ascii")
        openssl("x509", "-req", "-in", csr, "-CA", "ca.crt", "-CAkey", key,
                "-set_serial", "2", "-days", "30", "-extfile", ext, "-out", "server.crt")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory")
    generate(parser.parse_args().directory)
