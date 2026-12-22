"""Validate complete trials and derive per-run statistics and labelled plots."""
import argparse
from collections import defaultdict
import csv
import json
import math
from pathlib import Path
from statistics import mean

from matplotlib.figure import Figure

from experiments.load import SECOND


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stats(samples):
    ordered = sorted(samples)
    if not ordered:
        return "", ""
    return round(mean(samples), 4), round(ordered[math.ceil(.95*len(samples))-1], 4)


def read_csv(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def summarize(folder):
    cfg = json.loads((folder / "config.json").read_text())
    duration = cfg["seconds"]
    runs = range(1, cfg["runs"]+1)
    groups = defaultdict(list)
    for row in read_csv(folder / "load.csv"):
        groups[int(row["clients"]), int(row["run"])].append(row)
    require(set(groups) == {(n, r) for n in cfg["clients"] for r in runs},
            "Missing or unexpected load condition")
    summaries = []
    for (n, run), rows in sorted(groups.items()):
        slots = {(i, t) for i in range(n) for t in range(duration*cfg["rate_per_client"])}
        require(len(rows) == len(slots) == len({r["message_id"] for r in rows})
                and {(int(r["sender"]), int(r["tick"])) for r in rows} == slots,
                "Incomplete slots or duplicate message IDs")
        result = dict(kind="chat", clients=n, run=run, planned=len(rows))
        for key in ("sent", "stored", "msg", "delivered"):
            result[key] = sum(bool(r[key+"_ns"]) for r in rows)
        result["failed"] = sum(bool(r["failure"]) for r in rows)
        for r in rows:
            complete = all(r[key] for key in ("sent_ns", "stored_ns", "msg_ns", "delivered_ns"))
            require(complete != bool(r["failure"]), "Inconsistent failure flag")
            if r["sent_ns"]:
                require(int(r["due_ns"]) <= int(r["sent_ns"]) < duration * SECOND,
                        "Send outside measurement window")
            if complete:
                require(int(r["sent_ns"]) <= int(r["msg_ns"]) <= int(r["delivered_ns"])
                        and int(r["sent_ns"]) <= int(r["stored_ns"]) <= int(r["delivered_ns"]),
                        "Inconsistent event times")
        within = sum(bool(r["delivered_ns"]) and int(r["delivered_ns"]) < duration*SECOND
                     for r in rows)
        result["confirmed_per_s"] = round(within / duration, 4)
        for key, label in (("msg", "latency"), ("stored", "storage"), ("delivered", "ack")):
            samples = [(int(r[key+"_ns"])-int(r["sent_ns"]))/1e6 for r in rows if r[key+"_ns"]]
            result[label+"_mean_ms"], result[label+"_p95_ms"] = stats(samples)
        summaries.append(result)

    feedback = defaultdict(dict)
    for r in read_csv(folder / "feedback.csv"):
        require(r["environment"] == cfg["environment"], "Different environments")
        group = feedback[r["kind"], int(r["run"])]
        event = int(r["event"])
        delta = int(r["displayed_ns"]) - int(r["emitted_ns"])
        require(event not in group and delta > 0, "Invalid feedback event")
        group[event] = delta / 1e6
    require(set(feedback) == {(k, r) for k in ("typing", "read") for r in runs},
            "Missing or unexpected feedback condition")
    for (kind, run), events in sorted(feedback.items()):
        require(set(events) == set(range(1, 101)), "Expected 100 events")
        avg, p95 = stats(list(events.values()))
        summaries.append(dict(kind=kind, clients=2, run=run, planned=len(events),
                              latency_mean_ms=avg, latency_p95_ms=p95))
    return cfg, summaries


def plot(folder, cfg, rows):
    fig = Figure(figsize=(12, 8), layout="constrained")
    fig.suptitle("LANTalk  /  " + cfg["environment"].capitalize() + "  •  TLS",
                 fontsize=17, color="#12335d", weight="bold")
    axes = fig.subplots(2, 2).flat
    chat = [r for r in rows if r["kind"] == "chat"]
    panels = [
        ("Confirmed throughput", "Deliveries / s", ["confirmed_per_s"]),
        ("Chat  /  send to recipient decode", "Delay (ms)", ["latency_mean_ms", "latency_p95_ms"]),
        ("Chat  /  send to delivery confirmation", "Delay (ms)", ["ack_mean_ms", "ack_p95_ms"]),
        ("Feedback  /  emission to Tk display", "Delay (ms)", ["latency_mean_ms", "latency_p95_ms"]),
    ]
    for i, (title, ylabel, metrics) in enumerate(panels):
        ax = axes[i]
        labels = cfg["clients"] if i != 3 else ["typing", "read"]
        for j, metric in enumerate(metrics):
            offset = 0 if len(metrics) == 1 else (j-.5)*.36
            for x, label in enumerate(labels):
                values = [r[metric] for r in (chat if i != 3 else rows)
                          if r["clients" if i != 3 else "kind"] == label and r[metric] != ""]
                if not values:
                    continue
                legend = "Confirmed" if len(metrics) == 1 else ["Mean", "p95"][j]
                ax.bar(x+offset, mean(values), width=.32, color=["#2466cb", "#14a493"][j],
                       label=legend if x == 0 else None)
                ax.scatter([x+offset+(k-1)*.055 for k in range(len(values))],
                           values, color="#142942", s=22, zorder=3)
        ax.set_xticks(range(len(labels)), labels)
        ax.set_xlabel("Authenticated clients" if i != 3 else "Event")
        ax.set_ylabel(ylabel)
        ax.set_title(title, loc="left", weight="bold", fontsize=11)
        ax.set_axisbelow(True)
        ax.grid(axis="y", alpha=.22)
        ax.spines[["right", "top"]].set_visible(False)
        ax.set_ylim(bottom=0, top=ax.get_ylim()[1]*1.25)
        ax.legend(frameon=False, ncols=2, loc="upper left")
    fig.supxlabel("Dots show individual trials. Bars average the three trial statistics.",
                  fontsize=10)
    fig.savefig(folder / "results.png", dpi=150)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    cfg, rows = summarize(folder)
    with (folder / "summary.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["environment", *rows[0]], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(environment=cfg["environment"], **row))
    plot(folder, cfg, rows)
