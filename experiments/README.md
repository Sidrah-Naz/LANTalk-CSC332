# Stage 7A · single-host loopback measurements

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
