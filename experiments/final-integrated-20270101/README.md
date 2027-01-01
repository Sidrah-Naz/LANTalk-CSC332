# Fresh R6 measurement package (revision ae233b72c2124125f674d27c66c092862b58b36a)

All current measured conditions run on one isolated cloud Linux host using localhost TCP/TLS. No physical routed LAN, two-laptop test, real loss, link-rate cap, or injected propagation delay is claimed. The environment's AF_NETLINK access is denied even in a user network namespace, so the prior routed lab cannot be repeated here. Prior repository evidence is not overwritten.

- `loopback/`: standard exercises `experiments.load`, `experiments.feedback`, `experiments.report`, 3 repeats each.
- `contention/`: unshaped loopback variant of existing `lab.trial.run_one`, using `lab.peer.serve`, 40 s, 10 msgs/s, with 10 MiB transfer at second 5 for the file condition. This is not comparable to the prior 5 Mbit/s link unless condition is clearly separated.
- `partial-overlap/`: incomplete initial run interrupted due overlap with integrated regression, deliberately NOT pooled into final analysis.
- The exact measured commit is in MEASURED_COMMIT.txt. Environment details are in environment.txt. Full run logs show timestamps and completed trials. Commands may be repeated with a new output directory; never overwrite a completed trial folder.

The GUI feedback benchmark observes outgoing typing/read protocol events and actual rendered state through Tk windows. Chat scalability is an application-level send-to-decode and delivery-confirmation benchmark, not raw network propagation RTT.

## Validated load and feedback outcomes

| Clients | Configured aggregate rate (messages/s) | Total sent/delivered (3 x 60 s) | Pooled mean latency (ms) | Pooled p95 latency (ms) | Pooled mean ACK latency (ms) | Pooled p95 ACK latency (ms) |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 4 | 720 / 720 | 13.25 | 45.59 | 32.49 | 48.94 |
| 10 | 20 | 3,600 / 3,600 | 12.44 | 47.57 | 36.27 | 58.24 |
| 20 | 40 | 7,200 / 7,200 | 15.93 | 49.46 | 42.42 | 65.40 |

All 11,520 chat samples delivered; zero delivery failures. The 300 typing-indicator observations have pooled mean/p95 30.48/33.17 ms; 300 read-indicator observations have pooled mean/p95 44.04/59.10 ms. The standard CSV summary contains per-trial metrics and the standard plot uses averages of those trial metrics instead of pooled sample percentiles shown here.

The executor restarted twice in the clean load phase. The complete runs already written to disk were retained and only missing complete runs were repeated using the same application revision, settings and Linux/Python versions, with different container hostnames. Interrupted rows and overlap runs are not included in the final tables. See `run-sequence.txt`, `environment*.txt`, `recovery-evidence/`, and individual logs for provenance.

## Comparison with prior routed simulation

The repository's pre-existing `lab/results/simulated/trials/summary.csv` describes a distinct older simulated routed setup, including a 5 Mbit/s bottleneck, 50 ms delay, and configured loss conditions. Those earlier results are not a measurement of this new integrated revision. The new contention experiment reuses the workload but runs without shaping on TCP/TLS localhost; it cannot show actual multi-host link characteristics or validate the earlier impairment results. Differences cannot be attributed solely to software changes.

## Validated unshaped contention outcomes

All six 40-second trials (three per condition, 10 scheduled messages/second) completed on the second reconnected cloud container (hostname 157730bb4ac0), from 10:57:06 to 11:01:40 UTC on 2027-01-01. The original lab summary function validated all 2,400 chat slots.

| Condition | Sent/delivered | Pooled mean delay (ms) | Pooled p95 delay (ms) |
|---|---:|---:|---:|
| Chat only | 1,200 / 1,200 | 2.44 | 4.56 |
| Chat plus file | 1,200 / 1,200 | 3.07 | 5.04 |

All three 10 MiB file transfers verified successfully, at 25.3332, 17.2637, and 17.7360 MiB/s. The measured transfer intervals themselves had per-trial mean chat delays of 25.06, 52.87, and 28.00 ms; those intervals are short on unshaped loopback, with few samples, and should not be overinterpreted. Overall zero chat failures were observed. The contention delay is scheduled-send to receiver decode, a distinct definition from the load experiment's actual send-to-receiver decode latency. The summary plot averages per-run metrics, while the table above pools raw samples.

Artifacts: `contention/chat.csv`, `contention/files.csv`, `contention/config.json`, `contention/summary.csv`, `contention/contention.png`, `contention/contention-summary.png`. Reproduce at the measured application revision with:
```sh
PYTHONPATH=. python path/to/run_loopback_contention.py path/to/new-output-directory
```
