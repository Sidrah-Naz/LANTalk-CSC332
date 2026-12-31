"""One client in the emulated routed LAN: node.py CFG NAME ROLE OUT [FILE] [--default-buffers]"""
import csv, json, sys, threading, time, secrets
from pathlib import Path
sys.path.insert(0, "/tmp/w/app")
import shared.tls
cfgp, name, role, out = sys.argv[1:5]
file = sys.argv[5] if len(sys.argv) > 5 and sys.argv[5] != "-" else None
if "--default-buffers" in sys.argv:
    shared.tls.limit_buffers = lambda s: None
from client.network import Client
from client.transfers import Transfers
cfg = shared.tls.load_config(cfgp)
C = time.perf_counter_ns
rows, transfers, stop = {}, None, threading.Event()
c = Client(cfg)
c.register(name, "emulated-pass-1234"); assert c.login(name, "emulated-pass-1234")["type"] == "LOGIN_OK"
transfers = Transfers(c, Path(out).parent / ("dl_" + name))
pings = {}
def reader():
    try:
        while True:
            e = c.receive(); t = C()
            k = e["type"]
            if k == "MSG": c.delivered(e)
            elif k in ("STORED", "DELIVERED"): rows.setdefault(e["message_id"], {})[k.lower()] = t
            elif k == "FILE_START":
                transfers.handle(e); transfers.tell(e["transfer_id"], "ACCEPT")
            elif k.startswith("FILE") or "transfer_id" in e: transfers.handle(e)
    except (OSError, EOFError, ValueError) as x:
        if not stop.is_set(): print("reader ended", repr(x), flush=True)
threading.Thread(target=reader, daemon=True).start()
print("ready", flush=True)
if role == "recv":
    sys.stdin.readline(); stop.set(); transfers.close(); c.close(); sys.exit()
start = C(); item = None; fs = fe = None
def watch():
    global fe
    while not item.ended: time.sleep(.005)
    fe = C()
for n in range(400):
    due = start + n * 100_000_000
    time.sleep(max(0, (due - C()) / 1e9))
    if n == 50 and file:
        fs = C(); item = transfers.offer(file, "client_a"); threading.Thread(target=watch, daemon=True).start()
    mid = secrets.token_hex(16); r = rows.setdefault(mid, {}); r["n"] = n; r["due"] = due; r["sent"] = C()
    c.message(c.private_id("client_a"), "x" * 128, mid)
    r["returned"] = C()
end = C() + 60_000_000_000
while C() < end and (any("delivered" not in r for r in rows.values()) or (item and not item.ended)): time.sleep(.05)
time.sleep(.1)
with open(out, "w", newline="") as f:
    w = csv.writer(f); w.writerow("n due_ms sent_ms returned_ms stored_ms delivered_ms".split())
    for r in sorted(rows.values(), key=lambda r: r["n"]):
        w.writerow([r["n"]] + [f"{(r[k]-start)/1e6:.3f}" if k in r else "" for k in ("due", "sent", "returned", "stored", "delivered")])
json.dump(dict(state=item and item.state, detail=item and item.detail, bytes=item and item.size,
    start_ms=fs and (fs-start)/1e6, end_ms=fe and (fe-start)/1e6), open(out + ".json", "w"))
stop.set(); transfers.close(); c.close()
