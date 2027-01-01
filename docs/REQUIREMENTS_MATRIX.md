# CSC-332 P2 individual audit

Scope covers the submitted Appendices A+B and the Fall 2026 handout, sections 3–11. The routed run used G05. Confirm instructor feedback before sign-off. S = Sidrah Naz, F = Fatimah Adeel, B = both. Verified means the cited path ran in the stated environment: cloud loopback, G05 virtual routed lab, or two physical devices on one Wi-Fi subnet. Planned schemas do not establish working features.

| Requirement | Owner | Implementation | Check or evidence | Status and dependency |
|---|---|---|---|---|
| R1 socket protocol, framing, state | S | shared/framing.py, shared/protocol.py | test_framing.py, test_protocol.py, [contract](protocol.md) | Verified TCP framing and validation. Protocol and state diagrams are included in the report draft. |
| R2 concurrency, 20 clients | S | server/main.py, client/network.py | test_twenty_live_sessions, load.csv | Integrated cloud loopback: 2/10/20 clients, three runs each, 11,520/11,520 delivered. Earlier intermittent disconnects were observed on prior revisions; this does not establish reliability on every link. |
| R2 UDP, loss and delay | F | server/discovery.py, client/discovery.py, client/presence.py | [G05 evidence](../lab/results/g05-wsl-20270101/README.md) | G05 WSL2 discovery recovered after two dropped replies. Three runs each at 0/5/10% loss and 50 ms delay. |
| R3 VLSM, forwarding, DHCP/NAT | F | [lab/](../lab/README.md) scripts | [G05 evidence](../lab/results/g05-wsl-20270101/README.md) | G05 WSL2 verified /27 and /28 routing, DHCP and isolated WAN NAT. Physical routing remains unmeasured. |
| R4 link and physical | F | Lab interfaces | [G05 evidence](../lab/results/g05-wsl-20270101/README.md) | Virtual ARP and MAC rewrite verified. Physical Wi-Fi negotiated rates: Windows 130 Mbit/s Tx/Rx; Mac 144 Mbit/s Tx (802.11n). These are not measured physical throughput. No direct wired comparison. |
| R5 Wireshark | B | TLS server and client | [G05 evidence](../lab/results/g05-wsl-20270101/README.md) | G05 header export covers TTL, DHCP, ARP, NAT, TLS and retry. Physical Wi-Fi capture documents TCP/TLS and UDP sessions. Original captures remain private for instructor submission. |
| R6 load and feedback | S | experiments/load.py, feedback.py, report.py | [Results](../experiments/README.md) | Verified three repeats per condition on loopback. Retain failed attempts |
| R6 transfer contention | F | server/files.py, client/transfers.py, shared/fairlock.py | [G05 evidence](../lab/results/g05-wsl-20270101/README.md) | G05 WSL2 measured three paired 5 Mbit/s runs with and without a 10 MiB file. |
| R7 accounts and TLS extension | S | server/accounts.py, shared/tls.py | [G05 evidence](../lab/results/g05-wsl-20270101/README.md) | G05 routed TLS 1.3 accepted the intended server and rejected the wrong CA and hostname. |
| R7 input and access checks | S | shared/protocol.py, server/chat.py | test_bad_frames_isolated, test_group_permissions, test_receipt_permissions_and_retries | Verified. Report threats including impersonation, forged receipts and resource exhaustion |
| R8 engineering | B | README, requirements.txt, config, tests, server logging | pip check, pytest, Git history | The integrated revision passed 160 regression tests; both physical desktops and both original authors are verified in their respective evidence and main history. Fatimah's original implementation commit (`046e454`) is retained in main. See the contribution history for attribution. |
| P2 private and group messages | S | server/chat.py, client/network.py | test_private_chat, test_group_permissions | Verified, open membership |
| P2 history, replay and deduplication | S | server/chat.py, client/network.py | test_history_restart_and_paging, test_offline_window_restart, test_lost_ack_and_history_merge | Verified. Inbox cache is volatile |
| P2 desktop and typing/READ extension | S | client/gui.py, desktop_session.py | test_desktop.py, feedback.csv | Verified in cloud test windows and physical Windows/Mac session; feedback benchmark is separate cloud loopback evidence. |
| P2 discovery and live contacts | F | server/discovery.py, client/discovery.py, client/presence.py, client/gui.py | test_discovery.py, test_presence.py, test_desktop_files.py | Verified on Linux loopback and physical Windows/Mac Wi-Fi. G05 discovery was answered locally by R1. |
| P2 file transfer | F | server/files.py, client/transfers.py, client/gui.py | test_files.py, test_desktop_files.py | Verified in loopback, routed WSL and separate Windows/Mac sessions; physical small-file integrity and routed file verification are distinct evidence. |
| Week 10 proposal | B | Submitted externally per team | Appendices A+B | Confirm instructor repository access |
| Week 12 review | B | Git log, Appendix C | Historical progress inspection: ten local commits before audit, nine then on remote; Fatimah's original commit is now retained on main. | Pending 15+ combined meaningful commits from both, one-page note with screenshot, counts and 3–5 minute two-machine recording |
| Week 14 submission | B | Handout sections 6–9 | No final package verified | Narrated 4:55 backup demo and technical evidence are available. Final report/slides, submission ZIP and private peer forms remain to be finalized. |

## Evidence inventory

- Repository paths: tests/ contains the named tests. docs/evidence/{signin,register,private,group,replay}.png are Stage 8A Windows loopback Tk captures. Earlier cloud screenshots remain in the history at 82868d5. experiments/cloud/ contains config.json, load.csv, feedback.csv, summary.csv and results.png.
- Sidrah’s Windows workspace, outside Git: outputs/baseline/ and outputs/after/ contain the same five filenames. outputs/profile.csv and profile-after.csv are diagnostic samples. outputs/regression.txt records 101 passes. outputs/MiraLab.png, ZainLab.png, MiraTrace.png and ZainTrace.png are original window captures. outputs/loopback.pcapng includes a group send. outputs/replay.pcapng covers corrected private replay. Decode TCP 5050 as TLS on Npcap loopback. Neither proves routing. Obtain originals from Sidrah for review.
- Stage 8 Windows recheck on ca1959a: 101 passed in 140.99 s, zero skips (work/stage8.log). A new targeted load-disconnect test passed separately. No experiment was rerun during Stage 8.

## Joint checklist

1. Confirm group allocation, instructor feedback and Week 12 evidence. If contributions remain absent, follow section 2’s written notification rule before Week 12.
2. Complete [Fatimah’s integration sequence](TEAMMATE_HANDOVER.md), test failure cases and repeat the two-laptop demonstration.
3. See [G05 results](../lab/results/g05-wsl-20270101/README.md) for virtual routing and all 18 trials, and [physical direct-LAN results](../lab/results/physical-direct-20270101/README.md). Two physical machines on different subnets and wired comparison remain outstanding.
4. Prepare 15–25 report pages plus appendices, coverage matrix, six IEEE references including two RFCs and textbook, signed contributions and AI declaration. Include code snapshot, report PDF and editable source, captures, experiment data and scripts, slides in both formats, backup video and repo.txt with URL and final hash. Rehearse the cross-subnet live capture and individual questions. Each member submits Appendix D privately.

## AI assistance record

Sidrah used OpenAI coding assistance for environment setup, implementation support, debugging, tests, experiment scripts, profiling, Tk interface refinement and documentation. Checks include real TLS sessions, automated regressions, raw CSV validation and packet inspection. This record does not establish independent authorship or instructor approval. Section 11 limits assistance to explanations, debugging and small snippets. Confirm any broader use with the instructor, document each use and human verification in the final report, and record Fatimah’s own declaration separately. See the [development assistance record](AI_ASSISTANCE.md); Fatimah supplies her own declaration.

## Stage 8A check

The Windows suite ran 102 tests. 101 passed and the Tk environment check failed to read ttk/scale.tcl. The file was present and that test passed in isolation. No skips. Both desktop tests passed in the full run. Check [feedback measurements](../experiments/README.md#stage-8a-desktop-feedback) separately from load results. The diagnostics show the connected peer and matched PING timing. No routing claim is inferred.

## 2027-01-01 integrated desktop verification

The redesigned desktop and bounded shared avatar application extension were tested on Linux/Tk against the real integrated TCP/TLS server: **160 tests passed, no skips** on source tree `3bb0c321e81fdea1219813d402a04d0343cfbabb`. [Actual screenshots and test output](evidence/final-cloud-loopback/README.md) show cloud loopback chat, group invitation/join, attachment transfer/integrity, profile photo sync, live session diagnostics and local history export. The original shutdown crash was reproduced and fixed; active file-transfer logout/close regressions pass. [Fresh loopback operation evidence](../lab/results/final-cloud-loopback/README.md) verifies discovery, certificate identity checks, message and file exchange, and PING/PONG. These are **not** physical Windows/Mac or routed-lab results. For physical setup details see the [physical checklist](PHYSICAL_CAPTURE_CHECKLIST.md).

## 2027-01-01 two-device validation and R6 reruns

[Physical direct LAN](../lab/results/physical-direct-20270101/README.md) verified Windows and Mac real clients on one subnet, TLS 1.3, UDP discovery, private and group messaging, read receipts, copy/forward, attachment SHA-256 and cross-device avatar display. Wrong-port behavior and recovery worked. [Actual Windows app screenshots](evidence/physical-direct-20270101/README.md) are from real execution; additional private artifacts include the original PCAPNG and Wireshark screenshots. The G05 virtual routing results are separate from this same-subnet run. [Fresh R6 experiments](../experiments/final-integrated-20270101/README.md) completed load, GUI feedback and unshaped file contention on the integrated revision. Earlier shaped simulation is not a new physical measurement.

The [final narrated backup demo](demo/LANTalk_G05_Submission_Demo_4m55s.mp4) is 4 minutes 55 seconds, with genuine screen evidence. It shows the separate physical and virtual test environments; it is not proof of a live two-physical-host cross-subnet demonstration.
