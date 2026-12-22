"""Configuration paths default to the repository root."""
import json
from pathlib import Path
import socket
import ssl

ROOT = Path(__file__).resolve().parents[1]


def load_config(path):
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    for key in ("database", "certificate", "private_key", "ca_certificate"):
        if key in cfg:
            cfg[key] = ROOT / cfg[key]
    return cfg


def server_context(cfg):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cfg["certificate"], cfg["private_key"])
    return context


def connect_tls(cfg, timeout=15):
    context = ssl.create_default_context(cafile=str(cfg["ca_certificate"]))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.hostname_checks_common_name = False
    address = cfg["server_address"], cfg["tcp_port"]
    raw = socket.create_connection(address, timeout)
    try:
        return context.wrap_socket(raw, server_hostname=cfg["tls_server_name"])
    except Exception:
        raw.close()
        raise
