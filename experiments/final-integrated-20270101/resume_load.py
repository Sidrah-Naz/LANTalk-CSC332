"""Resume experiments.load after an external process interruption, retaining complete runs only.
Run with PYTHONPATH=. python resume_load.py OUTPUT_FOLDER. Uses unchanged trial().
"""
from experiments import load
from datetime import datetime, timezone
from pathlib import Path
import csv
import json
import sys
import subprocess

folder = Path(sys.argv[1])
cfg = json.loads((folder/"config.json").read_text())
expected = dict(clients=load.CONDITIONS, runs=load.REPEATS, seconds=load.SECONDS,
                rate_per_client=load.RATE, payload_bytes=len(load.TEXT))
if any(cfg[k] != v for k,v in expected.items()):
    raise SystemExit("Saved configuration does not match current benchmark harness")
revision = subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
if revision != "ae233b72c2124125f674d27c66c092862b58b36a":
    raise SystemExit("Incorrect measured revision")
path = folder/"load.csv"
with path.open(newline="") as f:
    reader = csv.DictReader(f)
    fields = reader.fieldnames
    groups = {}
    for row in reader:
        groups.setdefault((int(row["clients"]),int(row["run"])),[]).append(row)
for (n,r),rows in groups.items():
    slots={(i,t) for i in range(n) for t in range(load.SECONDS*load.RATE)}
    if len(rows) != len(slots) or {(int(x["sender"]),int(x["tick"])) for x in rows} != slots:
        raise SystemExit(f"Incomplete persisted rows for {n}/{r}; refusing to pool")
with path.open("a",newline="") as f:
    writer=csv.DictWriter(f,fieldnames=fields,lineterminator="\n")
    for n in load.CONDITIONS:
        for r in range(1,load.REPEATS+1):
            if (n,r) in groups:
                print("Retained completed run", n,r,flush=True)
                continue
            stamp=datetime.now(timezone.utc).isoformat()
            print(stamp,n,r,flush=True)
            rows=load.trial(n)
            for row in rows:
                writer.writerow(dict(clients=n,run=r,start_utc=stamp,**row))
            f.flush()
            print("completed",len(rows),"failed",sum("failure" in row for row in rows),flush=True)
            if "--one" in sys.argv[2:]:
                sys.exit(0)
