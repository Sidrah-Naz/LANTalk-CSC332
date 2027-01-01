#!/usr/bin/env bash
# Print R1's state as report evidence: bash lab/show.sh | tee r1-state.txt
source "$(dirname "$0")/common.sh"
run() { echo; echo "\$ $*"; "$@" || true; }
date --iso-8601=seconds
run ip -br -4 address
run ip route
run sysctl net.ipv4.ip_forward
run ip neigh
run systemctl is-active dnsmasq lantalk-discovery
echo; echo "DHCP leases:"
cat /var/lib/misc/dnsmasq.leases 2>/dev/null || echo "(none yet)"
run tc qdisc show dev "$LANA_IF"
