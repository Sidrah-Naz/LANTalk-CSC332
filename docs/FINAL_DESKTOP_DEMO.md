# LANTalk: final desktop rehearsal

This is a native Python/Tk application, not a web deployment. The display and networking remain separate: the client talks to an authenticated TCP/TLS server, and UDP discovery/presence runs over the LAN.

## 1. Install and start one local test

Clone the final branch, enter the repository, and install Python with Tk and OpenSSL 3. On macOS use a Python distribution with working Tk; on Windows include Tcl/Tk when installing Python. Verify with `python -m tkinter` (or `python3 -m tkinter`).

Create a virtual environment, activate it, then run `python -m pip install -r requirements.txt`. On a fresh development checkout only, run `python -m server.devcert secrets`. This certificate targets localhost, not the routed demo. Never copy private keys to a client.

| Action | Windows (from repo root) | macOS/Linux |
|---|---|---|
| server | `scripts\run-server.cmd` | `sh scripts/run-server.sh` |
| desktop client | `scripts\run-client.cmd` | `sh scripts/run-client.sh` |
| explicit client config | `scripts\run-client.cmd lab\out\client\laptop-a.json` | `sh scripts/run-client.sh lab/out/client/laptop-a.json` |
| run tests | `python -m pytest -q` | `python -m pytest -q` |

On Windows the client CMD launcher can be double-clicked once dependencies are installed. Keep the server terminal open while clients are connected; the GUI is a separate native window. The launcher uses config/local.json if it exists; server configs must be supplied explicitly when not using the example.

## 2. Conduct the real multi-host demo

Use the supplied [routed lab guide](../lab/README.md). Set the instructor-assigned group number before recording. Two physical laptops host the clients; the server and router can be separate VMs. The routed demonstration requires two IP subnets and at least three hosts, not just two clients on one hotspot. The current Windows-oriented lab script assumes VirtualBox and an isolated Ethernet link; adapt adapter names and commands to the actual Mac/Windows hardware. Never bridge a DHCP-serving demonstration VM to campus or a home network.

Verify each host's IP/mask/gateway, router forwarding, traceroute and the trusted server certificate/SAN. Both clients use the same server and public CA with distinct accounts. Use screen sharing or switch projector inputs to show both actual laptop windows; the server can run in a VM without a GUI. Ensure any screen-sharing connection does not bridge the isolated routing/DHCP lab.

Suggested 3–5 minute backup recording and live flow:

1. Show two client screens, IP/subnets and server endpoint; use UDP Find server and sign into two accounts.
2. Send a private message, type a draft, observe delivered/read and show actual message details and live presence.
3. Create a group, choose a contact, send invitation, explicitly join on receiver, exchange group messages.
4. Sign one account out, send message, sign back in and show offline replay/history.
5. Offer a real image/document; accept, verify SHA-256, open the saved file. Show file state and media gallery. Change a small test avatar and fetch it on the other client.
6. Show session activity, TLS version, PING/PONG RTT and saved experiment results. Capture actual traffic on authorized lab interfaces using Wireshark. Open the latest .pcapng and annotate protocol layers.
7. Finish by signing out/closing both clients cleanly.

## 3. Final evidence on the actual lab

- Use `lab/capture.sh` and Wireshark on authorized interfaces only. Show Ethernet MAC changes across router, ARP request/reply, IPv4 TTL and forwarding, TCP setup/teardown, TLS encrypted data, UDP discovery/retry, DHCP and NAT where configured. Save the original .pcapng; convert a genuine .pcap via Wireshark Save As if necessary.
- Use `lab/trial.py`, `lab/report.py`, `experiments/load.py` and `experiments/feedback.py` as documented. Make new output folders, keep raw CSVs and three repeats per required condition. Preserve both prior simulations and physical lab outputs separately with exact measured revision and environment.
- The Evidence and Performance pages read saved files; they do not automatically capture packets or invent metrics. Display only real measurements and identify historical/repeated trial data.
- For the final report, refer to the source commit, actual run environment, real screenshot/capture paths and measured conditions. Do not label the cloud screenshots as two-machine evidence.
