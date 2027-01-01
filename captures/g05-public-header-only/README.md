# G05 routed virtual lab: public capture copies
These PCAP copies are derived from the genuine 2027-01-01 Windows WSL G05 captures. Frame timestamps, captured prefix, original wire lengths, and Ethernet/IPv4/TCP/UDP/ICMP headers are retained. ARP messages retain their virtual hardware addresses. All transport/application payloads are deliberately removed; Wireshark may show packet size truncated. No missing packets or payloads are fabricated. A 24-byte empty file means no matching frames were recorded at that interface.

The original PCAPs and raw Wireshark screenshots are in the private instructor submission ZIP. Original hashes are recorded in evidence/checksums.json in that ZIP. These public copies are not a substitute for the originals when assessing DHCP options, discovery JSON, TLS handshakes, NAT payloads, or packet data. See the G05 safe packet CSV and summary in lab/results/g05-wsl-20270101 for annotated frame numbers.

This isolated one-laptop WSL experiment used virtual Ethernet, not two physical routed laptops. The actual physical Wi-Fi test is described in lab/results/physical-direct-20270101; original physical captures are private.
