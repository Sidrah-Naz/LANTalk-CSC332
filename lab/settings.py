"""Read lab.conf from Python. The group number stays in that one file."""
from pathlib import Path

LAB = Path(__file__).resolve().parent


def load(path=LAB / "lab.conf"):
    values = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    group = values.get("G", "")
    if not (group.isascii() and group.isdigit() and int(group) <= 255):
        raise SystemExit("Set G in lab/lab.conf to your group number (0 to 255).")
    net = f"10.1.{int(group)}"
    values.update(net=net, server=f"{net}.34")
    return values
