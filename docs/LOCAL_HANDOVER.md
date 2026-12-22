> Historical Stage 7A snapshot. For the current checkout use [the teammate handover](TEAMMATE_HANDOVER.md) and [audit](REQUIREMENTS_MATRIX.md).

# LANTalk · local handover after Stage 7A

Repository [Sidrah-Naz/LANTalk-CSC332](https://github.com/Sidrah-Naz/LANTalk-CSC332),
branch `main`, CSC-332 Section A, Fall 2026. Start the next conversation by
reading this file and checking Git status. The next phase is Windows
verification on Sidrah's machine once she authorizes it. Do not assume
the local clone, display, network or accounts have already been tested.

## Git and scope

| Commit | Milestone |
| --- | --- |
| 6e7267e | Initial layout |
| 9b4f5ee | Development environment |
| 903fb98, 8f60a73 | Framing, JSON and contracts |
| a59bb30 | TLS server, accounts and sessions |
| c12cddd | Private and group chat, acknowledgements and history |
| 446b6f0 | Replay, deduplication, typing, receipts and probes |
| b4eb097 | Desktop, evidence and benchmark application baseline |

Get the Stage 7A commit with `git log --diff-filter=A -1 --format=%H -- docs/LOCAL_HANDOVER.md`.
For an existing clone check `git status -sb`, `git remote get-url origin` and
`git fetch origin main`. Preserve local changes. If clean and on main, use
`git pull --ff-only origin main`. An older clone may have Stage 1 before
its attribution correction. Stop on divergence and compare history with
Sidrah. Never force-push, reset or overwrite teammate work.

Before each commit check `git var GIT_AUTHOR_IDENT` and
`git var GIT_COMMITTER_IDENT`. Sidrah's approved project identity is
Sidrah Naz with verified address f2024-1268@bnu.edu.pk on Sidrah-Naz.
Use repository-local configuration only in her own checkout. Cloud hooks
do not transfer to a clone. Never apply this identity to Fatimah's work.
Check diffs, secrets and relevant tests before routine approved pushes to
main. Verify the remote SHA and GitHub attribution. Ask before destructive
changes, security decisions, architecture or role changes and conflicts.
Keep stage reports concise with every path, status, purpose, actual checks,
SHA, push and blockers.

## Windows setup (PowerShell)

Install Git, Python 3.12 including Tcl/Tk, and OpenSSL 3 on PATH.
In VS Code select the checkout's .venv interpreter. No activation or
execution policy change is required. For a fresh checkout only run

```powershell
git clone --branch main https://github.com/Sidrah-Naz/LANTalk-CSC332.git
cd LANTalk-CSC332
```

From the root create a fresh local environment if absent. Never copy a
Linux virtual environment to Windows.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
openssl version
.\.venv\Scripts\python.exe -m tkinter
```

Close the Tk test window. Run the suite on an interactive desktop. Check
for skips and record actual counts. Tests launch isolated servers and
generate temporary certificates. Keep the screenshot environment variable
LANTALK_CAPTURE unset on a personal desktop.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -q tests/test_desktop.py
```

Generate development keys once in a **new** directory. The localhost
certificate expires after 30 days. If secrets already exists, inspect
its purpose first. Use a fresh subdirectory and adjust config/local.json
when renewing. Do not check in secrets, runtime databases or local config.

```powershell
.\.venv\Scripts\python.exe -m server.devcert secrets
.\.venv\Scripts\python.exe -m server.main config/example.json
```

Leave that terminal open. In each of two additional terminals at the root run

```powershell
.\.venv\Scripts\python.exe -m client.gui config/example.json
```

Register different temporary lab accounts (3–32 ASCII letters, digits or
underscores and a 12–128 character password). Sign in and check verified
TLS. Use the other username for a private conversation. Join the same
group by name. Check Unicode, pagination, typing expiry after three seconds,
Stored → Delivered → Read for private messages, and logout/reconnect with
an offline message. Restart the server with Ctrl+C and the same config
to check persistence. Confirm scaling, key bindings and fonts on Windows.
Cloud examples are in docs/evidence. Capture new evidence on the actual
machines. The sidebar is session-local, group join is open and group
delivery means at least one acknowledgement. Receipt alerts are live.
The deduplication cache is in memory. Pending replay is at least once.

## Code and ownership

- Sidrah owns GitHub, framing, TLS, accounts, messaging, history, offline
  replay, typing/read, desktop shell, load and feedback tests. See
  server/main.py, server/accounts.py, server/chat.py, shared/tls.py,
  shared/framing.py and shared/protocol.py. Keep worker-local SQLite
  connections, transactional storage, the session registry lock and
  frame send locks. Validate direction before authorization.
- client/network.py is the reusable TLS API. client/desktop_session.py
  owns the command queue and reader. Only client/gui.py updates Tk.
  Use docs/protocol.md for fields, limits and error behavior. New live
  events can arrive while history is being fetched.
- Fatimah owns UDP discovery and presence, live contacts, file transfer,
  lab routing, loss, transfer impact and network plots. DISCOVER/ANNOUNCE
  may populate the endpoint only. Preserve configured TLS trust and name.
  HEARTBEAT/ONLINE_LIST belong on UDP with five-second refresh and expiry
  after three misses. Session IDs are public labels. Resolve spoofing
  protection before integration. Use the sidebar extensions frame for
  contacts and the command queue for FILE_* over TLS. Agree on acceptance,
  24 KiB raw chunks, safe temporary paths, size and SHA-256 verification,
  per-chunk locking and progress. These features are pending.
- Both review integration, evidence, contributions and presentation.
  See docs/work-plan.md. Keep genuine Git contributions from both students.
  Check Week 12's 15+ combined commits, one-page note and two-machine
  recording separately. Declare AI help with setup, implementation, tests,
  documentation, measurement scripts and analysis, including how results
  were checked. Section 11 is narrower than the reported verbal guidance.
  Confirm expectations with the instructor and explain all submitted work.

## Local experiments

Run on the intended laptop with other heavy jobs closed. Each harness
starts disposable servers. Keep the two feedback windows visible and
undisturbed. Use a fresh destination each time and review outputs before
committing. These commands measure **local loopback** only.

```powershell
$out = "experiments/windows-" + (Get-Date -Format yyyyMMdd-HHmmss)
.\.venv\Scripts\python.exe -m experiments.load $out --environment local
.\.venv\Scripts\python.exe -m experiments.feedback $out --environment local
.\.venv\Scripts\python.exe -m experiments.report $out
```

Compare with experiments/cloud and experiments/README.md. Keep the nine
60-second trials and three 100-event trials per feedback type. Distinguish
receiver decode, confirmation and GUI display delays. Never subtract
unsynchronized host clocks.

## Routed lab and Wireshark still required

Wait for group number G. Use the proposal's 10.1.G.0/24 VLSM plan with
LAN-B /27 and LAN-A /28. Fatimah's Ubuntu router forwards between private
Ethernet and host-only services. Verify at least three hosts, routing
tables, traceroute, link speeds and physical versus virtual paths. Set
server bind_address and client server_address in ignored config/local.json.
Issue a certificate with the actual DNS or IP SAN. Match tls_server_name,
distribute only the trusted CA certificate and keep private keys on the
server. Scope firewall permissions to the authorized private lab.

Install Wireshark with Npcap on the authorized Windows hosts. Select the
correct interfaces on both sides of R1. Start before connection or DHCP,
stop after teardown. Keep original .pcapng files under captures/. Record
interfaces, ports, hosts, workload, timestamps and commit. Inspect ARP,
MAC changes, IP TTL, ID, flags and lengths, TCP handshake, sequence/ACK,
window and teardown, TLS encrypted payload and failed certificate trust.
Correlate one full exchange with sanitized application events. Never
publish TLS secrets. Capture UDP discovery, lost first ANNOUNCE and retry,
DHCP DORA and separate NAT translation when integrated. No cloud packet
capture was possible. Do not substitute the GUI screenshots for packets.

Fatimah's pending trials include the 5 Mbit/s bottleneck, 128-byte chat
at 10/s for 40 seconds with and without a 10 MiB transfer at second 5,
0/5/10% loss and 50 ms delay alone. Repeat each condition three times.
Retain CSV, labelled plots and failure counts. Complete the report,
coverage matrix, references, signed contributions, AI declaration, slides,
backup demo, live routed demo and final ZIP using the handout.

## Cloud verification baseline

All 101 tests passed under Xvfb after correcting a test race between the
recipient GUI repaint and the sender receiving DELIVERED. No application
behavior changed in Stage 7A. Security checks exercised certificate trust
and name mismatch, invalid credentials, malformed and oversized frames,
forged receipts, unauthorized history, contention and lost connections.
The repository scan found no tracked runtime database, actual passwords,
tokens or private keys. The protocol tests use dummy strings.

Nine load trials confirmed all 11,520 messages, including 20 confirmations
in the drain at 20 clients. The two Tk windows measured 300 typing and 300
READ events. READ display latency rose with conversation length in all
three trials. Profile client/gui.py Desktop.render on Windows. Compare the
same workload before considering changes. Consult experiments/README.md
and experiments/cloud/summary.csv. The cloud host denied raw packet sockets.
