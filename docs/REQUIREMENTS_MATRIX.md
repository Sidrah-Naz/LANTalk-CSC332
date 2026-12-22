# CSC-332 P2 individual audit

Scope covers the submitted Appendices A+B and the Fall 2026 handout, sections 3–11. Separate instructor feedback and the allocated group number were unavailable. Confirm both before sign-off. S = Sidrah Naz, F = Fatimah Adeel, B = both. Verified means the cited path ran on one host. Planned schemas do not establish working features.

| Requirement | Owner | Implementation | Check or evidence | Status and dependency |
|---|---|---|---|---|
| R1 socket protocol, framing, state | S | shared/framing.py, shared/protocol.py | test_framing.py, test_protocol.py, [contract](protocol.md) | Verified TCP. Final state diagrams due in report |
| R2 concurrency, 20 clients | S | server/main.py, client/network.py | test_twenty_live_sessions, load.csv | Verified loopback. Intermittent disconnects remain |
| R2 UDP, loss and delay | F | UDP schemas only | No impairment runs | Pending discovery and routed lab |
| R3 VLSM, forwarding, DHCP/NAT | F | config/example.json and planned R1 | No tables or traceroute yet | Pending three hosts on two subnets |
| R4 link and physical | F | Lab interfaces | No Ethernet or speed evidence | Pending ARP, MAC changes and medium comparison |
| R5 Wireshark | B | TLS server and client | Local replay.pcapng | Partial. Annotate handshake, teardown, TTL, sequences, windows and app correlation. Capture UDP recovery |
| R6 load and feedback | S | experiments/load.py, feedback.py, report.py | [Results](../experiments/README.md) | Verified three repeats per condition on loopback. Retain failed attempts |
| R6 transfer contention | F | Relay and router pending | No shared-stream run | Pending capped-link trials |
| R7 accounts and TLS extension | S | server/accounts.py, shared/tls.py | test_trust_and_name, test_access, TLS capture | Verified localhost. Routed SAN and rejection evidence due |
| R7 input and access checks | S | shared/protocol.py, server/chat.py | test_bad_frames_isolated, test_group_permissions, test_receipt_permissions_and_retries | Verified. Report threats including impersonation, forged receipts and resource exhaustion |
| R8 engineering | B | README, requirements.txt, config, tests, server logging | pip check, pytest, Git history | Partial. Second laptop setup and both authors needed |
| P2 private and group messages | S | server/chat.py, client/network.py | test_private_chat, test_group_permissions | Verified, open membership |
| P2 history, replay and deduplication | S | server/chat.py, client/network.py | test_history_restart_and_paging, test_offline_window_restart, test_lost_ack_and_history_merge | Verified. Inbox cache is volatile |
| P2 desktop and typing/READ extension | S | client/gui.py, desktop_session.py | test_desktop.py, feedback.csv | Verified in test windows. Personal desktop launch confirmation pending |
| P2 discovery and live contacts | F | shared/protocol.py only | Schema tests only | Pending UDP I/O and contact UI |
| P2 file transfer | F | FILE schemas only | No relay or digest test | Pending acceptance, progress and integrity |
| Week 10 proposal | B | Submitted externally per team | Appendices A+B | Confirm instructor repository access |
| Week 12 review | B | Git log, Appendix C | Ten local commits before audit, nine on remote at inspection, no F author observed | Pending 15+ combined meaningful commits from both, one-page note with screenshot, counts and 3–5 minute two-machine recording |
| Week 14 submission | B | Handout sections 6–9 | No final package verified | Pending report, ZIP, slides, demo and private peer forms |

## Evidence inventory

- Repository paths: tests/ contains the named tests. docs/evidence/{signin,register,private,group,replay}.png are Stage 8A Windows loopback Tk captures. Earlier cloud screenshots remain in the history at 82868d5. experiments/cloud/ contains config.json, load.csv, feedback.csv, summary.csv and results.png.
- Sidrah’s Windows workspace, outside Git: outputs/baseline/ and outputs/after/ contain the same five filenames. outputs/profile.csv and profile-after.csv are diagnostic samples. outputs/regression.txt records 101 passes. outputs/MiraLab.png, ZainLab.png, MiraTrace.png and ZainTrace.png are original window captures. outputs/loopback.pcapng includes a group send. outputs/replay.pcapng covers corrected private replay. Decode TCP 5050 as TLS on Npcap loopback. Neither proves routing. Obtain originals from Sidrah for review.
- Stage 8 Windows recheck on ca1959a: 101 passed in 140.99 s, zero skips (work/stage8.log). A new targeted load-disconnect test passed separately. No experiment was rerun during Stage 8.

## Joint checklist

1. Confirm group allocation, instructor feedback and Week 12 evidence. If contributions remain absent, follow section 2’s written notification rule before Week 12.
2. Complete [Fatimah’s integration sequence](TEAMMATE_HANDOVER.md), test failure cases and repeat the two-laptop demonstration.
3. Collect both sides of R1, DHCP DORA, separate NAT translation, routes, physical rates and discovery retry. Repeat loss at 0/5/10% and delay alone at 50 ms. Compare 40 s of 128-byte chat at 10/s over 5 Mbit/s with and without a 10 MiB transfer at second five. Run each condition three times. Preserve CSV, labelled plots and original captures.
4. Prepare 15–25 report pages plus appendices, coverage matrix, six IEEE references including two RFCs and textbook, signed contributions and AI declaration. Include code snapshot, report PDF and editable source, captures, experiment data and scripts, slides in both formats, backup video and repo.txt with URL and final hash. Rehearse the cross-subnet live capture and individual questions. Each member submits Appendix D privately.

## AI assistance record

Sidrah used OpenAI coding assistance for environment setup, implementation support, debugging, tests, experiment scripts, profiling, Tk interface refinement and documentation. Checks include real TLS sessions, automated regressions, raw CSV validation and packet inspection. This record does not establish independent authorship or instructor approval. Section 11 limits assistance to explanations, debugging and small snippets. Confirm any broader use with the instructor, document each use and human verification in the final report, and record Fatimah’s own declaration separately.

## Stage 8A check

The Windows suite ran 102 tests. 101 passed and the Tk environment check failed to read ttk/scale.tcl. The file was present and that test passed in isolation. No skips. Both desktop tests passed in the full run. Check [feedback measurements](../experiments/README.md#stage-8a-desktop-feedback) separately from load results. The diagnostics show the connected peer and matched PING timing. No routing claim is inferred.
