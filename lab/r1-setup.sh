#!/usr/bin/env bash
# Turn a fresh Ubuntu Server 24.04 VM into R1: addresses, forwarding, DHCP and
# the discovery responder. Run with the NAT adapter connected, on the VM console:
#   sudo bash lab/r1-setup.sh
source "$(dirname "$0")/common.sh"
need_root
for i in "$LANB_IF" "$LANA_IF" "$WAN_IF"; do need_if "$i"; done
[[ $CLIENT_B_MAC =~ ^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$ ]] ||
    die "Set CLIENT_B_MAC in lab/lab.conf, for example 3c:52:82:aa:bb:cc."
REPO=$(dirname "$LAB_DIR")
[[ -f $REPO/server/discovery.py ]] || die "server/discovery.py is missing. Copy the whole project folder to R1."

echo "== Packages =="
# The DHCP settings are written first, so dnsmasq never starts with its defaults.
install -d /etc/dnsmasq.d
cat > /etc/dnsmasq.d/lantalk.conf <<CONF
# DHCP only. port=0 switches DNS off.
port=0
# Serve LAN-B and nothing else. LAN-A stays static.
interface=$LANB_IF
bind-dynamic
dhcp-authoritative
dhcp-range=$NET.3,$NET.30,255.255.255.224,1h
dhcp-host=$CLIENT_B_MAC,$CLIENT_B
dhcp-option=option:router,$R1_LANB
log-dhcp
CONF
packages=(dnsmasq traceroute tcpdump ethtool nftables)
if ! dpkg -s "${packages[@]}" >/dev/null 2>&1; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y "${packages[@]}"
fi
modprobe sch_netem || die "This kernel cannot simulate loss. Run: sudo apt install linux-generic, then reboot."

echo "== IPv4 forwarding =="
echo 'net.ipv4.ip_forward=1' > /etc/sysctl.d/90-lantalk.conf
sysctl -p /etc/sysctl.d/90-lantalk.conf

echo "== Static addresses =="
# The uplink stays down until nat.sh turns it on, so the lab is offline by default.
cat > /etc/netplan/90-lantalk.yaml <<CONF
network:
  version: 2
  ethernets:
    $LANB_IF:
      dhcp4: false
      optional: true
      addresses: [$R1_LANB/27]
    $LANA_IF:
      dhcp4: false
      optional: true
      addresses: [$R1_LANA/28]
    $WAN_IF:
      dhcp4: true
      optional: true
      activation-mode: manual
CONF
chmod 600 /etc/netplan/90-lantalk.yaml
netplan apply

echo "== Discovery responder =="
mkdir -p "$LAB_DIR/out"
cat > "$LAB_DIR/out/r1.json" <<CONF
{
  "server_address": "$SERVER",
  "tcp_port": $TCP_PORT,
  "udp_port": $UDP_PORT,
  "discovery_network": "$NET.0/27"
}
CONF
[[ -z ${SUDO_USER:-} ]] || chown -R "$SUDO_USER" "$LAB_DIR/out"
cat > /etc/systemd/system/lantalk-discovery.service <<CONF
[Unit]
Description=LANTalk discovery responder for LAN-B
After=network.target

[Service]
User=${SUDO_USER:-root}
WorkingDirectory=$REPO
ExecStart=/usr/bin/python3 -m server.discovery lab/out/r1.json
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
CONF
systemctl daemon-reload
systemctl enable dnsmasq lantalk-discovery
systemctl restart dnsmasq lantalk-discovery

bash "$LAB_DIR/nat.sh" off
bash "$LAB_DIR/show.sh"
echo
echo "R1 is ready. It hands out addresses on $LANB_IF, so connect that adapter only to the cable between the two laptops."
