#!/usr/bin/env bash
# Separate NAT demonstration on R1's uplink: sudo bash lab/nat.sh on|off
source "$(dirname "$0")/common.sh"
need_root
need_if "$WAN_IF"
nft delete table ip lantalk_nat 2>/dev/null || true
case ${1:-} in
on)
    nft -f - <<RULES
table ip lantalk_nat {
    chain postrouting {
        type nat hook postrouting priority srcnat;
        # Only the uplink is translated. LAN-A and LAN-B keep their addresses.
        ip saddr $NET.0/24 oifname "$WAN_IF" counter masquerade
    }
    chain forward {
        type filter hook forward priority filter;
        iifname "$WAN_IF" ct state established,related accept
        iifname "$WAN_IF" counter drop
    }
}
RULES
    networkctl up "$WAN_IF"
    for _ in {1..20}; do
        ip route show default dev "$WAN_IF" | grep -q . && break
        sleep 1
    done
    ip route show default dev "$WAN_IF" | grep -q . || die "The uplink got no address. Is adapter 3 set to NAT and connected?"
    ip -br -4 address show dev "$WAN_IF"
    nft list table ip lantalk_nat
    echo "NAT is ON." ;;
off)
    networkctl down "$WAN_IF"
    echo "NAT is OFF and the uplink is down." ;;
*) die "Usage: sudo bash lab/nat.sh on|off" ;;
esac
