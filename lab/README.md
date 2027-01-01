# Routed lab

R1 joins two networks cut from 10.1.G.0/24. The server and client A are on LAN-A (10.1.G.32/28). Client B is on LAN-B (10.1.G.0/27) and can only reach the server through R1.

| Host | Address | Set by |
| --- | --- | --- |
| R1 | 10.1.G.1 on LAN-B, 10.1.G.33 on LAN-A | static |
| Server | 10.1.G.34 | static |
| Client A | 10.1.G.35 | static |
| Client B | 10.1.G.2 | DHCP reservation on R1 |

**Final evidence (G05, 1 January 2027):** [routed WSL2 results](results/g05-wsl-20270101/README.md) document a real isolated virtual network on one Windows laptop, including routing, DHCP, NAT, discovery recovery and 18 trials. [Physical direct-LAN results](results/physical-direct-20270101/README.md) document two laptops on one private Wi-Fi subnet. These are separate experiments; two physical machines on different subnets and a wired comparison remain unverified. Files under `results/simulated/` are earlier cloud VM evidence, not the final G05 measurements.

First set `G=` in `lab.conf` to the group number. Every address, certificate and script uses that one line. Until it is set, the lab stops with a message.

## One laptop, one person

R1, the server and both clients run as separate Linux network namespaces on one machine. Each has its own adapters, ARP table, routes and firewall. The packets, routing, DHCP, NAT and TLS are real. The cables are virtual.

1. In PowerShell as administrator, install Ubuntu, then restart if asked and choose a username:

   ```
   wsl --install -d Ubuntu-24.04
   wsl --update
   ```

2. In a normal PowerShell window, go to the project folder (the one that contains `lab`) and run everything:

   ```
   wsl -d Ubuntu-24.04 -u root bash lab/onelaptop.sh all
   ```

   This takes about 20 minutes. Keep the laptop plugged in and awake. If the trials are interrupted, run it with `up` and then `trials` instead of `all`, and finished runs are kept.

3. Make the plots on Windows:

   ```
   python -m lab.report lab/results/one-laptop/trials
   ```

If it says the kernel lacks `sch_netem`, run `wsl --update` and `wsl --shutdown`, then try again. If that doesn't help, install Ubuntu Server 24.04 in VirtualBox, copy the project folder in and run `sudo bash lab/onelaptop.sh all` there. The same script works in both.

Short on time? `up` and then `evidence` takes about two minutes and produces everything except the timed measurements.

### What you get

| File | Shows |
| --- | --- |
| `results/one-laptop/1-routing.txt` | Addresses, routes, forwarding, traceroute both ways, TTL |
| `2-dhcp.txt` | Discover, Offer, Request, ACK and the lease log |
| `3-tls-chat-file.txt` | Right certificate accepted, two wrong ones rejected, one SYN on both sides of R1 |
| `4-discovery-retry.txt` | First ANNOUNCE dropped at client B's firewall, retry with the same nonce |
| `5-nat.txt` | Source address before and after translation, and the offline case |
| `6-link-rates.txt`, `results/linkrate.csv` | Throughput through R1 and inside LAN-A |
| `results/one-laptop/trials/` | Contention, loss and delay CSV files, summary and three plots |
| `../captures/*.pcap` | The same traffic for Wireshark, `lanb` and `lana` being the two sides of R1 |

In Wireshark, use **Decode As** to read TCP port 5050 as TLS. Useful filters are `arp`, `dhcp`, `udp.port == 5051`, `tcp.flags.syn == 1`, `tcp.flags.fin == 1` and `tcp.analysis.retransmission`. Match a packet across both sides with `tcp.seq_raw`.

### What to write in the report

> The routed lab was run on one laptop. R1, the server and both clients were separate Linux network namespaces joined by virtual Ethernet links. The proposal planned two laptops and an Ethernet cable. That would have added a physical link with a measurable rate, a second operating system and separate hardware. The outside host in the NAT demonstration was also virtual, at the documentation address 198.51.100.1.

For the final G05 run, reference the measured revision and actual evidence in `results/g05-wsl-20270101/`. The two-device physical Wi-Fi demonstration remains separate.

## How the trials work

Client B sends client A 128-byte private messages at 10/s for 40 s. The delay runs from the scheduled send time to the DELIVERED receipt, both on client B's clock. In the file condition a 10 MiB transfer starts on the same connection at second 5. R1 shapes only the direction toward the server.

| Condition | R1 setting |
| --- | --- |
| `cap5`, `cap5+file` | 5 Mbit/s |
| `loss0`, `loss5`, `loss10` | 0%, 5% and 10% random loss |
| `delay50` | 50 ms added delay |

Each runs three times. A message without a receipt counts as failed and is left out of the mean and p95. `r1-conditions.txt` holds R1's packet and drop counters for every condition.

## Two laptops (optional)

R1 and the server are Ubuntu Server 24.04 VMs in VirtualBox on laptop A. Laptop B is connected by Ethernet cable. R1 answers DHCP requests, so never bridge it to a university or home network.

1. **VirtualBox network.** Create a host-only network with IPv4 10.1.G.35, mask 255.255.255.240, and its DHCP server off.
2. **R1 VM.** Adapter 1 bridged to Ethernet, adapter 2 on the host-only network, adapter 3 NAT. **Server VM:** adapter 1 NAT for now. Tick OpenSSH while installing both.
3. **Laptop B**, administrator PowerShell in the project folder: `powershell -ExecutionPolicy Bypass -File lab\windows.ps1 B`. Copy the MAC line it prints into `lab.conf`, and turn Wi-Fi off.
4. **Copy the project to both VMs.** On laptop A run `python -m http.server 8000` in the folder holding the project ZIP. In each VM run `curl -O http://$(ip route show default | awk '{print $3; exit}'):8000/NAME.zip` and unpack it with `python3 -m zipfile -e NAME.zip .`
5. **R1**, on its own console: `sudo bash lab/r1-setup.sh`
6. **Server:** run `python3 -m lab.prepare`, switch its adapter to host-only, then run `sudo bash lab/server-setup.sh` and `python3 -m server.main lab/out/server/server.json`.
7. **Laptop A**, administrator PowerShell: `powershell -ExecutionPolicy Bypass -File lab\windows.ps1 A`
8. **Both laptops:** copy `lab/out/client` from the server with `scp -r`, starting on laptop A. Never copy `lab/out/server`, which holds the private key.
9. **Check:** `python -m client.discovery lab/out/client/laptop-b.json`, `python -m lab.check_tls`, `tracert -d 10.1.G.34`. For the window, use `python -m client.gui` with the same config file.
10. **Measure:** `python -m lab.peer lab/out/client/laptop-a.json` on laptop A, then `python -m lab.trial lab/out/client/laptop-b.json lab/results/two-laptops --environment two-laptops` on laptop B with the same password. It says when to run `impair.sh` on R1.
11. **Capture on R1:** `sudo bash lab/capture.sh chat`. For NAT use `sudo bash lab/nat.sh on`, `sudo bash lab/capture.sh nat 0 wan` and `sudo bash lab/nat.sh off`. For the lost ANNOUNCE use `windows.ps1 block` and `unblock` on laptop B while discovery runs.
12. **Afterwards:** `windows.ps1 undo` on both laptops.

## What was tested

On an Ubuntu 24.04 VM in the cloud (kernel 6.8, Python 3.12.3), with a placeholder group number: the whole of `onelaptop.sh`, and `r1-setup.sh`, `impair.sh`, `nat.sh`, `capture.sh` and DHCP with a separate simulated client. NAT there was checked from the translated addresses in the capture. `tests/test_lab.py` covers the Python tools on loopback.

Not tested: WSL, VirtualBox, `server-setup.sh`, and `windows.ps1` beyond a syntax check.
