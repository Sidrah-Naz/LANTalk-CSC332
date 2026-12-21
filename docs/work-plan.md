# P2 ownership and verification

| Week | Sidrah Naz | Fatimah Adeel |
| --- | --- | --- |
| 10 | Repository, TCP framing, TLS, Tkinter shell | R1, two LANs, DHCP, NAT, UDP discovery |
| 11 | Login, private and group chat, SQLite history | Presence, contacts, chunk and SHA-256 tests |
| 12 | Offline replay, deduplication, history tests, progress note | File relay, send/receive, progress, two-laptop recording |
| 13 | Typing, receipts, load, event timing and TLS tests | File impact, loss, delay and routed captures |
| 14 | Chat, protocol and load analysis, setup and ZIP | File and LAN analysis, network plots and backup video |

Both review code and present. Maintain genuine contributions from both members.
Week 12 needs a one-page note, 3–5 minute two-machine recording and at least
15 combined commits with both authors represented, per the proposal.

## Integration dependencies

Agree on endpoint configuration, session identity, errors and UI events.
Fatimah's discovery supplies the endpoint for Sidrah's authenticated TLS
connection. Presence needs login state. File relay shares the chat connection
and per-frame write lock. Keep worker-local SQLite connections and queue
background events for the Tk thread.

## Verification boundaries

- Cloud (R1, R2, R6–R8) — test raw sockets, malformed input, TLS trust and name rejection,
  salted PBKDF2 login, chat and replay, concurrency up to at least 20 clients,
  extension timing and integrated transfer integrity. Only setup checks exist today.
- Windows — recreate the environment on both laptops, check native Tk interaction,
  paths, certificates, firewall and two-machine demo. Run the proposed 2/10/20-client
  workloads and measure typing and read display delays on one clock.
- Routed lab (R2–R7) — use the allocated group block for at least three hosts
  across two subnets. Verify routes, DHCP and separate NAT test. Capture ARP,
  MAC changes, TTL, TCP setup/teardown, protected traffic and UDP retry.
  Record link rates and compare physical and virtual paths. Repeat each loss,
  delay and file contention condition three times. Preserve original captures,
  CSV and labelled plots for at least three metrics.

## Points to settle before integration

The proposal fits P2. Its sequence includes STORED but the message table lacks
its fields. Specify these separately from DELIVERED. Clarify whether UDP session
IDs are public identifiers before exposing any reusable login credential.
For R5, plan how to correlate encrypted traffic with application events without
publishing private keys. Distinguish sender-clock confirmation delay from
one-way delivery. Group allocation remains pending.
