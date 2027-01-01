# LANTalk actual two-device demo and capture checklist

The direct two-device run was completed on 1 January 2027: [Windows/Mac Wi-Fi results](../lab/results/physical-direct-20270101/README.md) document real TLS, UDP discovery, chat, receipts, file integrity and avatar synchronization on one subnet. [G05 WSL routing results](../lab/results/g05-wsl-20270101/README.md) are a separate virtual routed lab on one laptop. The clouds tests at `ae233b72c2124125f674d27c66c092862b58b36a` are separate again. The following checklist supports repeating the direct run and preparing the still-unverified two-physical-device cross-subnet demo.

## Quick private LAN, two actual laptops (direct same-subnet demo)

1. Connect both physical machines to the **same private phone hotspot or private home lab Wi-Fi**, with no unrelated devices on the test segment. Do not use BNU's shared network for capture or scan tests. Get IPv4 address of each laptop: Windows `ipconfig`, Mac `ipconfig getifaddr en0` (confirm active Wi-Fi interface in Network Settings if en0 is different).
2. On both laptops, clone/check out the same final Git commit from the verified repo and install dependencies. Windows PowerShell: `python -m venv .venv`; `.\.venv\Scripts\Activate.ps1`; `python -m pip install -r requirements.txt`. Mac: `python3 -m venv .venv`; `source .venv/bin/activate`; `python -m pip install -r requirements.txt`. Confirm `python -m tkinter` opens a test window and `openssl version` works on the **server** machine.
3. Use Windows as server if available. Run the provided helper from the repository root, substituting actual Windows Wi-Fi IPv4 in place of 192.168.1.100. It issues a fresh certificate matching the real IP address; no validation disabled. Do not copy the server private key or SQLite database.

   Windows PowerShell:
   ```powershell
   $env:PYTHONPATH = (Get-Location).Path
   python -m lab.prepare_direct_pair 192.168.1.100
   python -m server.main secrets/direct-demo/server/server.json
   ```
   Mac alternative server:
   ```bash
   python -m lab.prepare_direct_pair 192.168.1.100
   python -m server.main secrets/direct-demo/server/server.json
   ```

4. Copy **only** `secrets/direct-demo/client/` (public `ca.crt` + `client.json`) to the same relative folder in the second clone. Keep `secrets/direct-demo/server/` private. If Windows firewall blocks the server, allow Python for the *private* hotspot only, or on an administrator PowerShell create scoped rules and remove them after capture:
   ```powershell
   New-NetFirewallRule -DisplayName 'Temporary LANTalk TCP demo' -Direction Inbound -Protocol TCP -LocalPort 5050 -RemoteAddress LocalSubnet -Profile Private -Action Allow
   New-NetFirewallRule -DisplayName 'Temporary LANTalk UDP demo' -Direction Inbound -Protocol UDP -LocalPort 5051 -RemoteAddress LocalSubnet -Profile Private -Action Allow
   ```
   Do not turn off the entire firewall. If the hotspot isolates clients, use a different private router/hotspot or wired private link. If server IP changes, regenerate the identity and copy the new client bundle.
5. Start **Wireshark first** on the active Wi-Fi interface of one or both laptops. Enter a capture filter with actual server/client IPs, e.g. `(host 192.168.1.100 or host 192.168.1.101) and (tcp port 5050 or udp port 5051)`. For own-device ARP capture add `or (arp and (ether host <server MAC> or ether host <client MAC>))` substituting the actual MACs. If the endpoint MACs aren't known, omit ARP rather than capturing unrelated traffic. If hostname mismatch occurs, do not bypass certificate validation.
6. On both laptops, open separate terminals in their clone and run:
   ```sh
   python -m client.gui secrets/direct-demo/client/client.json
   ```
   Register distinct temporary test users and sign in. Demonstrate Find server (broadcast may be unsupported on a particular hotspot; manual server IP remains valid), private chat, group invitation/join, typing, read status, file upload and accept, matching SHA-256, avatar if deployed, and logout. Ensure the file transfer succeeds on both devices before the video. On receiver inspect the saved file hash e.g. Mac `shasum -a 256 <file>` / Windows `Get-FileHash <file> -Algorithm SHA256`; compare same source file on sender. Optionally server certificate trust rejection test with a deliberate wrong identity, then restore valid configuration.
7. Stop Wireshark after logout and save native **PCAPNG**: `direct-physical-laptop-a.pcapng` and `direct-physical-laptop-b.pcapng` if both captured. Keep original unedited files; no credentials, private key or personal file content in submission. Wireshark display filters: `tcp.port == 5050`, `udp.port == 5051`, `tls`, `tcp.flags.syn == 1`, `tcp.flags.fin == 1`, `arp`. If needed, Decode As → TLS for TCP port 5050. R5 annotate observed frame number and source/dest ports; application payload is encrypted so correlate timestamps with GUI/screenshots, not plaintext. Direct same-subnet capture does **not** establish router forwarding, two subnets, DHCP from R1, or NAT.
8. Save screenshots showing both physical machines, IP addresses, matched GUI chats, connection security, transfer/integrity, selected Wireshark packet details, and git hash. Cleanup the temporary rules after demo:
   ```powershell
   Remove-NetFirewallRule -DisplayName 'Temporary LANTalk TCP demo'
   Remove-NetFirewallRule -DisplayName 'Temporary LANTalk UDP demo'
   ```

## R3–R5 routed evidence (separate, REQUIRED for full network-layer rubric)

Use the project `lab/README.md` on a Windows laptop with Ubuntu WSL2 or Ubuntu VM. Set `G=` in `lab/lab.conf` to the **actual** allocated group number (not placeholder 99). Run from the repo root with the final revision; keep captures in a new run folder so no earlier evidence is overwritten.

```powershell
wsl -d Ubuntu-24.04 -u root bash lab/onelaptop.sh up
wsl -d Ubuntu-24.04 -u root bash lab/onelaptop.sh evidence
wsl -d Ubuntu-24.04 -u root bash lab/onelaptop.sh down
```
This creates R1, server, clients A/B and outside host inside **one operating system's separate virtual network namespaces** and produces routing/traceroute, DHCP DORA, NAT, MAC/TTL, TLS and discovery output plus `captures/*.pcap` (actual virtual packets). It does not substitute for a live two-machine demo. In Wireshark open each raw `.pcap`, Save As **pcapng** without filters or edits (or `editcap -F pcapng input.pcap output.pcapng`). Preserve actual output and label environment honestly. If the WSL/VM kernel lacks required `veth`, bridge, netem, etc., do not submit fabricated traces. Full physical routed lab instructions (R1/server VMs and second physical device) are in `lab/README.md` → Two laptops. For Mac client B, use its actual wired Ethernet MAC in the reservation instead of the Windows script; keep the link private and use DHCP or configure assigned static IP/gateway as instructed by the lab guide. This is a more involved setup; ask for live help if needed.
