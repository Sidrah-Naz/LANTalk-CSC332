"""Run LANTalk lab's 40-second workload without router shaping on local loopback.
Run from repository root: PYTHONPATH=. python run_loopback_contention.py OUTPUT_DIR
Uses the existing lab.trial.run_one and lab.peer.serve; no network namespace
or traffic-control commands and no claimed injected rate/loss/delay.
"""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import secrets
import subprocess
import sys
import threading
from statistics import mean

from matplotlib.figure import Figure
from experiments.load import server
from lab import peer, trial, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--one", action="store_true", help="Complete one missing run, then stop")
    args = parser.parse_args()
    folder = args.output
    folder.mkdir(parents=True, exist_ok=True)
    plan = dict(trial.FULL)
    conditions = ["loopback", "loopback+file"]
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    cfg = dict(environment="cloud unshaped loopback (one Linux machine)", revision=revision,
               clock="perf_counter on sender", os=platform.platform(), python=platform.python_version(),
               conditions=conditions, quick=False, **plan, injected_impairment=None)
    config_path=folder/"config.json"
    if config_path.exists():
        previous=json.loads(config_path.read_text())
        if any(previous[k] != cfg[k] for k in ("revision","conditions","seconds","rate","file_bytes","repeats")):
            raise SystemExit("Saved run configuration differs")
    else:
        with config_path.open("x",encoding="utf8") as f:
            json.dump(cfg,f,indent=2)
    completed=trial.finished_runs(folder/"chat.csv")
    existing_chat=report.read(folder/"chat.csv")
    existing_files=report.read(folder/"files.csv")
    for c,r in completed:
        rows=[x for x in existing_chat if x["condition"]==c and int(x["run"])==r]
        if len(rows)!=plan["seconds"]*plan["rate"] or {int(x["tick"]) for x in rows}!=set(range(plan["seconds"]*plan["rate"])):
            raise SystemExit(f"Persisted incomplete run {c}/{r}; separate before resume")
        if c.endswith("+file") and not any(x["condition"]==c and int(x["run"])==r for x in existing_files):
            raise SystemExit(f"Missing persisted file metadata for {c}/{r}; separate before resume")
    for repetition in range(1, plan["repeats"]+1):
        for condition in conditions:
            if (condition,repetition) in completed:
                print("Retained",condition,repetition,flush=True)
                continue
            print(f"{datetime.now(timezone.utc).isoformat()} {condition} repeat {repetition}", flush=True)
            with server() as conf:
                password = secrets.token_urlsafe(24)
                receiver = peer.sign_in(conf, peer.RECEIVER, password)
                def receive():
                    try:
                        peer.serve(receiver)
                    except (OSError, EOFError, ValueError):
                        pass
                worker = threading.Thread(target=receive)
                worker.start()
                try:
                    chat, files = trial.run_one(conf, password, plan, condition, repetition,
                                                condition.endswith("+file"))
                    trial.append(folder/"chat.csv", trial.CHAT_FIELDS, chat)
                    if files:
                        trial.append(folder/"files.csv", trial.FILE_FIELDS, files)
                finally:
                    receiver.close()
                    worker.join()
            if args.one:
                return
    chat, files = report.read(folder/"chat.csv"), report.read(folder/"files.csv")
    summary = report.summarize(cfg, chat, files)
    fields = ("condition run planned failed mean_ms p95_ms during_file_mean_ms "
              "during_file_p95_ms file_mib_s file_result").split()
    with (folder/"summary.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(summary)
    note = f"Unshaped cloud loopback · {revision[:12]} · 128 B at 10/s, 40 s, 3 runs per condition"
    labels = ["Chat only", "Chat + 10 MiB transfer"]
    colors = ["#2563eb", "#0d9488"]
    fig = Figure(figsize=(9,7), layout="constrained")
    axs = fig.subplots(3,1,sharex=True)
    for rep, ax in enumerate(axs, 1):
        for c, label, color in zip(conditions,labels,colors):
            rows = [r for r in chat if r["condition"]==c and int(r["run"])==rep and not int(r["failed"])]
            ax.plot([float(r["due_s"]) for r in rows], [float(r["delay_ms"]) for r in rows],
                    color=color, linewidth=1.2, label=label)
        for f in files:
            if int(f["run"]) == rep and f["result"]=="verified":
                ax.axvspan(float(f["start_s"]), float(f["end_s"]), color="#d1fae5", alpha=.8,
                           label="Verified transfer interval")
        ax.set_ylabel(f"Repeat {rep}\nDelay (ms)")
        ax.grid(alpha=.2)
        ax.set_ylim(bottom=0)
    axs[0].legend(fontsize=8, frameon=False, ncols=3)
    axs[-1].set_xlabel("Scheduled send time (s)")
    fig.suptitle("Chat latency during file contention (no injected bottleneck)", weight="bold")
    fig.supxlabel(note,fontsize=8)
    fig.savefig(folder/"contention.png",dpi=150)
    fig2 = Figure(figsize=(8,4.5), layout="constrained")
    ax=fig2.subplots()
    for j,metric in enumerate(("mean_ms","p95_ms")):
        for x,c in enumerate(conditions):
            vals=[r[metric] for r in summary if r["condition"]==c and r[metric]!=""]
            if not vals:
                continue
            off=(-.18,.18)[j]
            ax.bar(x+off,mean(vals),.32,color=colors[j],label=("Mean" if j==0 else "p95") if x==0 else None)
            ax.scatter([x+off]*len(vals),vals,color="#0f172a",s=24,zorder=3)
    ax.set_xticks(range(len(labels)),labels)
    ax.set_ylabel("Scheduled-to-delivered delay (ms)")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y",alpha=.2)
    ax.legend(frameon=False)
    fig2.suptitle("Mean and p95 per condition · unshaped loopback",weight="bold")
    fig2.supxlabel(note,fontsize=8)
    fig2.savefig(folder/"contention-summary.png",dpi=150)
    print("Completed and summarized", folder, flush=True)


if __name__=="__main__":
    main()
