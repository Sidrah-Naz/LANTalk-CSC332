"""Check the trial files, then write summary.csv and three labelled plots.

    python -m lab.report lab/results/run1
"""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import mean

from matplotlib.figure import Figure

INK, QUIET, GRID = "#191919", "#666666", "#e4e4e4"
BLUE, ORANGE = "#257de0", "#f47230"
NAMES = {"cap5": "Chat only", "cap5+file": "Chat during file transfer", "loss0": "0% loss",
         "loss5": "5% loss", "loss10": "10% loss", "delay50": "50 ms delay"}


def read(path):
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def p95(values):
    """Nearest rank: 95% of the samples are at or below this value."""
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def summarize(config, chat, files):
    transfers = {(f["condition"], f["run"]): f for f in files}
    planned = config["seconds"] * config["rate"]
    summary = []
    for condition in config["conditions"]:
        for run in map(str, range(1, config["repeats"] + 1)):
            rows = [r for r in chat if r["condition"] == condition and r["run"] == run]
            if len(rows) != planned or {int(r["tick"]) for r in rows} != set(range(planned)):
                raise SystemExit(f"{condition} run {run} has {len(rows)} of {planned} messages. "
                                 "Run lab.trial again with this folder to complete it.")
            delays = [float(r["delay_ms"]) for r in rows if r["failed"] == "0"]
            line = dict(condition=condition, run=run, planned=planned,
                        failed=planned - len(delays),
                        mean_ms=round(mean(delays), 2) if delays else "",
                        p95_ms=round(p95(delays), 2) if delays else "")
            transfer = transfers.get((condition, run))
            if transfer:
                line.update(file_result=transfer["result"], file_mib_s=transfer["verified_mib_s"])
                if transfer["result"] == "verified":
                    first, last = float(transfer["start_s"]), float(transfer["end_s"])
                    during = [float(r["delay_ms"]) for r in rows
                              if r["failed"] == "0" and first <= float(r["due_s"]) <= last]
                    if during:
                        line.update(during_file_mean_ms=round(mean(during), 2),
                                    during_file_p95_ms=round(p95(during), 2))
            summary.append(line)
    return summary


def style(axes):
    axes.set_facecolor("white")
    axes.grid(axis="y", color=GRID, linewidth=0.8)
    axes.set_axisbelow(True)
    axes.tick_params(colors=QUIET, length=0)
    for side in ("top", "right", "left"):
        axes.spines[side].set_visible(False)
    axes.spines["bottom"].set_color(GRID)


def finish(figure, title, note, path):
    figure.suptitle(title, x=0.02, ha="left", color=INK, fontsize=13, fontweight="bold")
    figure.text(0.02, 0.01, note, color=QUIET, fontsize=8)
    figure.tight_layout(rect=(0, 0.04, 1, 0.97))
    figure.savefig(path, dpi=160)
    print("Wrote", path)


def plot_timeline(folder, config, chat, files, note):
    runs = config["repeats"]
    figure = Figure(figsize=(9, 2.3 * runs + 1.4))
    panels = figure.subplots(runs, 1, sharex=True, sharey=True, squeeze=False)[:, 0]
    for run, axes in enumerate(panels, 1):
        style(axes)
        for f in files:
            if f["run"] == str(run) and f["result"] == "verified":
                axes.axvspan(float(f["start_s"]), float(f["end_s"]), color="#f3f3f3", zorder=0,
                             label="File transfer running")
        for condition, colour in (("cap5+file", ORANGE), ("cap5", BLUE)):
            rows = [r for r in chat if r["condition"] == condition and r["run"] == str(run)
                    and r["failed"] == "0"]
            axes.plot([float(r["due_s"]) for r in rows], [float(r["delay_ms"]) for r in rows],
                      color=colour, linewidth=1.8, label=NAMES[condition])
        axes.set_ylabel(f"Run {run}\ndelay (ms)", color=QUIET)
        axes.set_ylim(bottom=0)
    panels[-1].set_xlabel("Scheduled send time (s)", color=QUIET)
    panels[0].legend(frameon=False, labelcolor=INK, fontsize=9, ncols=3, loc="lower right",
                     bbox_to_anchor=(1, 1))
    finish(figure, "Chat delay with and without a file on a 5 Mbit/s link", note,
           folder / "contention.png")


def plot_bars(folder, summary, conditions, title, note, name):
    figure = Figure(figsize=(8, 4.4))
    axes = figure.subplots()
    style(axes)
    top = 0
    for offset, key, colour, label in ((-0.2, "mean_ms", BLUE, "Mean"), (0.2, "p95_ms", ORANGE, "p95")):
        for x, condition in enumerate(conditions):
            runs = [s[key] for s in summary if s["condition"] == condition and s[key] != ""]
            if not runs:
                continue
            value = mean(runs)
            top = max(top, *runs)
            axes.bar(x + offset, value, width=0.36, color=colour, label=label if x == 0 else None)
            axes.scatter([x + offset] * len(runs), runs, s=22, color=INK, zorder=3, linewidths=0,
                         label="Single run" if x == 0 and key == "p95_ms" else None)
            axes.annotate(f"{value:.0f}" if value >= 10 else f"{value:.1f}", (x + offset, max(runs)),
                          xytext=(0, 6), textcoords="offset points", ha="center", color=INK, fontsize=9)
    axes.set_xticks(range(len(conditions)), [NAMES[c] for c in conditions], color=INK)
    axes.set_ylabel("Delivery delay (ms)", color=QUIET)
    axes.set_ylim(0, top * 1.15 or 1)
    axes.legend(frameon=False, labelcolor=INK, fontsize=9, ncols=3, loc="lower right",
                bbox_to_anchor=(1, 1))
    finish(figure, title, note, folder / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    chat, files = read(folder / "chat.csv"), read(folder / "files.csv")
    summary = summarize(config, chat, files)
    fields = ("condition run planned failed mean_ms p95_ms during_file_mean_ms "
              "during_file_p95_ms file_mib_s file_result").split()
    with (folder / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(summary)
    print("Wrote", folder / "summary.csv")

    where = {"two-laptops": "Measured on the two-laptop lab",
             "one-laptop": "Measured on one laptop with virtual hosts",
             "simulated": "SIMULATED in a cloud VM, not measured on our laptops"}[config["environment"]]
    if config["quick"]:
        where += ". SHORT PRACTICE RUN, not for the report"
    note = (f"{where}. {config['message_bytes']}-byte messages at {config['rate']}/s for "
            f"{config['seconds']} s, {config['repeats']} run(s) per condition.")
    plot_timeline(folder, config, chat, files, note)
    plot_bars(folder, summary, ["cap5", "cap5+file"],
              "Chat delay on a 5 Mbit/s link", note, "contention-summary.png")
    plot_bars(folder, summary, ["loss0", "loss5", "loss10", "delay50"],
              "Chat delay with packet loss and added delay toward the server", note, "loss-delay.png")


if __name__ == "__main__":
    main()
