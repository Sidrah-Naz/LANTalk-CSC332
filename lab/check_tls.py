"""Show that the right server is accepted and wrong identities are rejected.

    python -m lab.check_tls
"""
import ssl

from lab.settings import LAB
from shared.tls import connect_tls, load_config

CASES = [("laptop-b.json", True), ("wrong-ca.json", False), ("wrong-name.json", False)]


def main():
    good = True
    for name, expected in CASES:
        try:
            with connect_tls(load_config(LAB / "out/client" / name)) as sock:
                accepted, detail = True, f"{sock.version()} {sock.cipher()[0]}"
        except ssl.SSLCertVerificationError as exc:
            accepted, detail = False, exc.verify_message
        good &= accepted == expected
        print(f"{'PASS' if accepted == expected else 'FAIL'}  {name:16} "
              f"{'accepted' if accepted else 'rejected'}: {detail}")
    raise SystemExit(0 if good else 1)


if __name__ == "__main__":
    main()
