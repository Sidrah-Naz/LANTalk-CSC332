# Real two-laptop direct LAN evidence (2027-01-01)

Tested application: `712adfd524487265ebffe4cadd88ccfe96b8e33e` (Mac also tested the visual-only sidebar patch in the later revision). A Windows laptop hosted an isolated temporary server; a MacBook Air connected over the same private Wi-Fi subnet. Real TLS 1.3, UDP discovery, private and group chat, read receipts, copy/forward, attachment integrity, and shared avatars were verified. Scripted GUI actions used test accounts; no real personal chat was collected.

- [Packet observations](analysis.txt) explains the capture scope and exact frames observed in TShark.
- [Packet CSV](packets.csv) contains header fields and protocol types; no UDP or TLS payloads.
- TCP 5050 setup frames 39–41; TLS frames 43, 45 and protected traffic; UDP 5051 discovery frames 101–102.
- Original PCAPNG SHA-256: `b4295d1f39305c4f28fd49777a88ad99e2cd979703934e23c1cd0dac37e7458c`. Keep the original PCAPNG and Wireshark screenshots in the private instructor submission archive because the capture includes test session identifiers and device identifiers. The public repository does not include raw packets from the physical devices.
- The two devices were on one subnet. The capture cannot establish routed VLSM, DHCP/NAT, ARP changes across a router, imposed packet loss, or physical link rate. Earlier simulated evidence is preserved and distinctly labeled.
