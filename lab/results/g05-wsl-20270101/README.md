# G05 routed measurements | 1 January 2027

[Routing and packet observations](G05-summary.txt) · [Filtered headers](G05-safe-headers.csv) · [Trial results](G05-results.txt) · [Per-run statistics](summary.csv)

The lab ran on one Windows laptop under Ubuntu in WSL2. Six Linux network namespaces connected by virtual Ethernet isolated the router, switch, clients, server and outside host. Group 05 used 10.1.5.0/27 and 10.1.5.32/28. Frame references identify packets within each private capture. The published CSV excludes payloads, link-layer addresses and raw TCP sequence numbers.

The router recorded 0, 181 and 361 packet drops in the 0%, 5% and 10% loss conditions. All 7,200 application messages arrived. The 5 Mbit/s chat-only baseline varied from 4.25 to 1,739.47 ms across three runs. We retained all runs. Each 10 MiB transfer passed the receiver's size and SHA-256 checks. The application saved outcomes only.

![Chat contention on the virtual link](contention.png)
![Virtual router loss and delay](loss-delay.png)

## Measurement scope

[Virtual TCP throughput](linkrate.csv) measures the namespace paths. [Windows Wi-Fi](wifi.txt) reported a later negotiated rate of 130 Mbit/s in each direction. A direct wired physical comparison remains unmeasured. The [two-laptop LAN](../physical-direct-20270101/README.md), [earlier simulation](../simulated/README.md) and [cloud loopback](../final-cloud-loopback/README.md) are separate datasets.

## Provenance

Revision `55c30eaa81e24f31e9fc48d3092bd8e781ab5415`, with `G=5` in the isolated checkout. The team ran [onelaptop.sh](../../onelaptop.sh) in the order `up`, `evidence`, `trials`, `down`. [impair.sh](../../impair.sh) applied each condition toward the server. [trial.py](../../trial.py) wrote [chat.csv](chat.csv), [files.csv](files.csv) and the [trial plan](config.json). [peer.py](../../peer.py) checked the files. [linkrate.py](../../linkrate.py) measured TCP throughput.

The summary uses the [report.py](../../report.py) summarizer. Pillow rendered the charts from the per-run means and nearest-rank p95s. Each bar averages three runs. Delay starts at the scheduled send time and ends at delivery receipt. Public packet fields were exported with TShark 4.6.9 using TLS decoding on TCP 5050.
