# Single-host loopback measurements

The checked-in cloud/ data uses the application at b4eb097 on one Linux
cloud instance (four CPU quota, Python 3.12.14, Xvfb for Tk). Traffic
stays on the configured loopback address. There is no physical link,
router, injected impairment or file transfer. The nine trials run serially.
Use the unchanged loopback config/example.json. The harness chooses a
free TCP port and verifies localhost against a fresh temporary test CA.

## Reproduce

From the repository root with dependencies installed and OpenSSL 3 on PATH,
use a fresh output directory. In the cloud shell with the Stage 1 tools run

```sh
export PATH="$PWD/.venv/tools/usr/bin:$PWD/.venv/bin:$PATH"
out=$(mktemp -d)
python -m experiments.load "$out" --environment cloud
xvfb-run -a -s "-screen 0 1720x720x24" python -m experiments.feedback "$out" --environment cloud
python -m experiments.report "$out"
```

Use --environment local and a real display on a laptop (see
../docs/LOCAL_HANDOVER.md). Leave both windows unobstructed. Do not run
load and feedback together. The raw CSV writers refuse to replace existing
files. To replot saved evidence use `python -m experiments.report experiments/cloud`.
The report checks trial completeness, message IDs, timing and event counts.

## Chat

Each run starts a separate server process, empty SQLite database and 2,
10 or 20 authenticated TLS connections. Each client sends to its successor
in a ring. A reader thread on each connection decodes incoming frames and
acknowledges MSG immediately. The two-second warm-up uses the same workload
and must finish successfully. Setup, warm-up, drain and teardown are excluded
from the offered 60 seconds. Connections close and temporary files are
discarded between trials.

Every 500 ms one scheduler submits one private 128-byte ASCII message per
client in index order. These are synchronized bursts at two messages/s per
client. The 128 bytes exclude metadata and framing. Each load.csv row
represents one planned message. start_utc labels the trial before setup.
All *_ns fields are offsets from the same timed phase start, measured using
time.perf_counter_ns in the single client process. due_ns is the target
slot. sent_ns is sampled before Client.message and retained on successful
send. Sender indices are zero based. Message IDs are random correlation
values, not session identifiers.

| Offset minus sent_ns | Meaning |
| --- | --- |
| stored_ns | Time until sender decodes STORED after database commit |
| msg_ns | Time until recipient decodes MSG, including client, TLS, routing and storage work |
| delivered_ns | Time until sender decodes DELIVERED after the recipient acknowledges |

Reader timestamps precede queue aggregation. The report converts ns to ms.
The database clock is never subtracted from client time. A failed slot
is missed, a send fails, or a required event is missing after five seconds
of drain. Counts include late completions during drain. confirmed_per_s
counts confirmations inside the 60-second window divided by 60. A broken
receiver or invalid event aborts the trial instead of silently dropping data.
These are application delays and achieved rates under a fixed offered load.
They do not estimate maximum capacity or isolated network latency.

## Typing and read events

Each of three independent runs starts a new server and two authenticated
Tk windows sharing one process and monotonic clock. Each event type gets
three discarded warm-ups then 100 serial observations. For each typing
sample a nonempty draft triggers active=true. Wait for the other window's
Typing… label, then clear the draft and wait for the label to reset.
For each read sample send a fresh private message to the already open
conversation. Match the resulting READ to the original message ID.

feedback.csv records offsets from the start of the GUI trial. Timing starts
immediately before the real client's typing or read call on its worker.
It ends after the peer's corresponding label has updated and Tk idle
rendering has been serviced. The observer pumps Tk with a 1 ms sleep
between checks. The measured interval includes TLS, server processing,
queue polling and Tk rendering. It excludes keystroke-to-worker delay,
human reading time and physical screen scanout. The chat grows throughout
each read run, so widget rebuild cost can affect later samples.

## Interpretation

summary.csv gives per-run arithmetic means and nearest-rank p95 (sorted
observation at ceil(0.95 × count)). Blank fields are inapplicable or
unobserved, never imputed zero. Feedback latency columns use displayed_ns
minus emitted_ns. results.png averages the three run statistics for each
bar and shows individual trial values as dots. An average of run percentiles
can differ from a percentile computed over pooled events.

## Preliminary cloud results

The table pools observations across three runs per condition. Each row's
sent, stored, received and delivery-confirmed counts were equal, with zero
failed slots. At 20 clients, 4, 5 and 11 confirmations respectively arrived
during the drain. The maximum start delay relative to a scheduled slot was
90.21 ms across all trials.

| Clients | Messages | Confirmed/s in window | Recipient mean / p95 (ms) | Confirmation mean / p95 (ms) |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 720 | 4.00 | 8.09 / 23.00 | 32.08 / 56.51 |
| 10 | 3,600 | 20.00 | 58.56 / 176.29 | 107.52 / 228.23 |
| 20 | 7,200 | 39.89 | 173.53 / 687.33 | 300.36 / 938.30 |

The confirmation tail at 20 clients exceeds the 500 ms interval between
bursts. Work overlaps even though all acknowledgements eventually arrived.
SQLite serializes writers and all processes compete for host resources.
These measurements cannot isolate the contribution of either factor.

Across 300 events each, typing averaged 31.10 ms (p95 37.54 ms) and READ
averaged 491.09 ms (p95 937.71 ms). READ averaged 129, 85 and 106 ms for the
first ten measured events in each run and 737, 760 and 794 ms for the last
ten. Desktop.render rebuilds the conversation and the two windows share
one Tk event loop. Profile that work locally before drawing conclusions
about the transport. No physical display or routed link was measured.


## Windows loopback

Compare 82868d5 with ca1959a. Use the Windows commands in [the handover](../docs/LOCAL_HANDOVER.md#local-experiments) with a new output path. The load harness now reports a disconnected recipient before composing its ID. It still aborts the trial. Do not combine incomplete trials with successful rows. See [evidence locations](../docs/REQUIREMENTS_MATRIX.md#evidence-inventory).

Python 3.14.3, Tcl/Tk 8.6, Python OpenSSL 3.0.18, Git OpenSSL 3.5.6. All 101 tests passed, zero skipped. Initial 99 passes and three errors came from a pytest ID exceeding the Windows environment limit and cascading teardown errors. Short labels retain the original oversized payload.

Pooled mean / nearest-rank p95 in ms. Three 60-second runs per size, two messages per second per client, 128 bytes. Same host, config, rates and workloads. Each completed set has 11,520 confirmed messages and zero failed slots. This excludes aborted attempts described below.

| Clients | Recipient before | Recipient after | Confirmation before | Confirmation after | Confirmed/s before → after |
|---|---|---|---|---|---|
|2|10.14 / 21.98|9.81 / 38.45|23.58 / 36.12|18.27 / 101.38|4 → 4|
|10|94.51 / 211.77|632.89 / 5071.30|148.85 / 247.80|819.26 / 6055.86|20 → 20|
|20|291.97 / 981.20|27.00 / 51.39|487.59 / 1312.75|55.20 / 78.44|39.88 → 40|

300 observations per type per build. READ display 1521.19 / 2724.48 → 32.60 / 49.07. First and last ten means pooled across runs 331.30 → 2608.20 before, 37.77 → 32.85 after. Typing 31.39 / 36.12 → 30.84 / 32.66. Both feedback clients share a Tk loop. Their documented geometry extends beyond the 1536 logical pixel desktop. Display times measure Tk updates, not screen scanout.

Separate diagnostic samples in profile.csv and profile-after.csv contain operation, message count (zero for server), elapsed ns. The pre-change Desktop.render mean at 4–13 and 94–103 messages grew from 32.98 to 126.26 ms, versus 0.68 and 0.68 after. Multiple rebuilds and Tk idle layout compound the delay. The client now appends cards, changes receipt labels in place and rebuilds on a changed prefix or conversation. Receipt-only updates leave scrolling untouched.

The baseline 12-second 20-client probe recorded 107.94 ms mean and 756.92 ms p95 entering BEGIN IMMEDIATE. Commit and protocol send p95 were 2.42 and 0.62 ms. Sampled stacks did not establish a send-lock bottleneck. The per-server chat writer lock queues storage and receipt transactions before SQLite retries, outside socket operations. Combined diagnostic samples including feedback show BEGIN p95 650.94 → 0.11 ms. The post-change load probe aborted early, so this is directional only. The comparison includes two simultaneous code changes and cannot isolate all scheduling effects.

Retain the outlier. At 10 clients after, run 2 averaged 1864.79 ms to receive versus 17.01 and 16.88 for runs 1 and 3. Maximum sender lateness was 8.56 ms. Delay was already present by STORED. The cause of this intermittent stall remains unknown. At two clients the tail also worsened. Investigate transaction wait, disk flush and worker scheduling together before further changes.

## Evidence and exceptions

Baseline 20-client run 3 and its first retry aborted with a cleared client username during private_id sorting. The second retry completed. No rows for aborted trials were emitted. The separate post-change diagnostic also hit this failure. Do not infer disconnect-free operation. Windows temporary database cleanup failed twice after changes (WinError 32). The last five load trials and post-change feedback used the same installed Python 3.14.3 executable directly for server children instead of the venv launcher. The experiment inputs and timed code were unchanged. This launcher difference and uncontrolled background load limit strict comparisons.

## Stage 8A desktop feedback

[Raw Windows loopback observations](desktop-feedback.csv) come from three runs of the existing feedback harness against the redesigned GUI under Python 3.14.3. Use the feedback command above with --environment local and a new directory. No load experiment was repeated. The two 840-pixel harness windows can exceed the desktop width. These are Tk event timings.

| Event | Count | Mean ms | Pooled p95 ms | First ten mean per run, pooled ms | Last ten mean per run, pooled ms |
|---|---:|---:|---:|---:|---:|
| Typing | 300 | 31.02 | 32.57 | 30.94 | 31.05 |
| Read | 300 | 65.32 | 95.87 | 41.60 | 72.64 |

Read feedback took longer than the Stage 7B optimized mean of 32.60 ms. Tests check stable card identity during append, receipt change and resizing. The difference between builds does not isolate widget cost from scheduling or other host workload. The original 1,521 ms baseline is retained above.

## 2027-01-01 integrated release retest

The [fresh measurement package](final-integrated-20270101/README.md) contains the exact integrated source revision, raw CSVs, validated summaries, plots, conditions, scripts and interrupted-run provenance. All 11,520 load messages and 2,400 unshaped contention messages were delivered; all three 10 MiB transfers verified. These are cloud loopback results, not physical routed measurements. The app's Performance insights page now defaults to the fresh saved results and retains earlier conditions separately.
