# Simulated network results

Made on one Linux computer on 31 December 2026 by Claude, for Sections 8.3 and 9 of the report.
This is not the two-laptop lab. Four Linux network namespaces stand in for the server, Client A,
Client B and R1, with 9 in place of the group number.

- `net.sh` builds the network, `run.sh` runs everything, `node.py` is one test client, `an.py` prints the summary.
  They need root, iproute2, tcpdump, traceroute and ethtool, and use the fixed folders /tmp/w/app and /tmp/w/emu.
- `chat-N.csv`, `file-N.csv`, `filedefault-N.csv`: one row per message, times in ms on Client B's clock.
  `chat` has no file, `file` uses the 128 KiB buffers, `filedefault` switches that setting off.
  The matching `.json` holds the file result and its start and end.
- `lan-b.pcap` and `lan-a.pcap`: both sides of R1, before the 5 Mbit/s limit. Open them in Wireshark.
- `routes.txt`, `qdisc.txt`, `discovery.txt`: command output.

The top-level files were measured with the version that has shared/safetls.py (Python 3.13.18). `before-tls-fix/` holds the same trials on the version before it.
