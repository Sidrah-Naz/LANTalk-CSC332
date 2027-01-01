#!/usr/bin/env bash
# The whole routed lab on one laptop. R1, the server and both clients are
# separate Linux network namespaces: each has its own adapters, addresses, ARP
# table, routes and firewall, joined by virtual cables. Works in WSL 2
# (kernel 6.6 or newer) or in any Ubuntu 24.04 VM. Run as root from the project folder:
#
#   bash lab/onelaptop.sh all        everything below, about 20 minutes
#   bash lab/onelaptop.sh up         build the network and start LANTalk
#   bash lab/onelaptop.sh evidence   routes, DHCP, NAT, TLS, discovery, captures
#   bash lab/onelaptop.sh trials     contention, loss and delay (about 17 minutes)
#   bash lab/onelaptop.sh practice   the same trials, short, not for the report
#   bash lab/onelaptop.sh down       remove the network again
#
# Text evidence and CSV files go to lab/results/, packets to captures/.
export LANTALK_ONE_LAPTOP=1
source "$(dirname "$0")/common.sh"
REPO=$(cd "$LAB_DIR/.." && pwd)
cd "$REPO"
export PYTHONDONTWRITEBYTECODE=1
ENVIRONMENT=${LANTALK_ENVIRONMENT:-one-laptop}
RESULTS=lab/results/$ENVIRONMENT
MAC_B=02:00:00:00:00:02
HOSTS=(lt-r1 lt-switch lt-server lt-a lt-b lt-outside)
OUTSIDE=198.51.100.1     # documentation address, stands for a host on the internet
UPLINK=198.51.100.2

r1() { ip netns exec lt-r1 "$@"; }
server() { ip netns exec lt-server "$@"; }
a() { ip netns exec lt-a "$@"; }
b() { ip netns exec lt-b "$@"; }

down() {
    for host in "${HOSTS[@]}"; do
        [[ -e /run/netns/$host ]] || continue
        # Only processes that run inside our own namespaces.
        ip netns pids "$host" | xargs -r kill 2>/dev/null || true
    done
    sleep 1
    for host in "${HOSTS[@]}"; do
        [[ ! -e /run/netns/$host ]] || ip netns del "$host"
    done
}

cable() { ip link add "$2" netns "$1" type veth peer name "$4" netns "$3"; }

background() {   # background HOST LOGNAME COMMAND...
    local host=$1 log=lab/out/$2.log
    shift 2
    ip netns exec "$host" setsid "$@" > "$log" 2>&1 < /dev/null &
}

wait_for() {     # wait_for LOGNAME TEXT
    for _ in {1..60}; do
        grep -q "$2" "lab/out/$1.log" 2>/dev/null && return
        sleep 0.5
    done
    cat "lab/out/$1.log" >&2
    die "$1 did not start."
}

packages() {
    local list=(python3 openssl iproute2 iputils-ping dnsmasq-base udhcpc nftables tcpdump traceroute ethtool)
    if ! dpkg -s "${list[@]}" >/dev/null 2>&1; then
        apt-get update
        DEBIAN_FRONTEND=noninteractive apt-get install -y "${list[@]}"
    fi
    for module in sch_netem sch_tbf bridge; do
        modprobe "$module" 2>/dev/null || die "The Linux kernel $(uname -r) has no $module. In WSL run 'wsl --update' and 'wsl --shutdown' in PowerShell, then try again. In a VM: apt install linux-generic, then reboot."
    done
}

identity() {
    # Keep the certificate unless the group number has changed since.
    if [[ -e lab/out/server/server.json ]] && ! grep -q "\"$SERVER\"" lab/out/server/server.json; then
        mv lab/out "lab/out.old-$(date +%s)"
    fi
    [[ -e lab/out/server/server.json ]] || python3 -m lab.prepare
    python3 - <<PY
import json, secrets
from pathlib import Path
out = Path("lab/out")
# SQLite needs a Linux disk, not a Windows folder shared into WSL.
cfg = json.loads((out / "server/server.json").read_text())
cfg["database"] = "$DATA/lab.sqlite3"
(out / "server/one-laptop.json").write_text(json.dumps(cfg, indent=2))
(out / "r1.json").write_text(json.dumps(dict(server_address="$SERVER", tcp_port=$TCP_PORT,
    udp_port=$UDP_PORT, discovery_network="$NET.0/27"), indent=2))
(out / "test-password").write_text(secrets.token_urlsafe(18))
PY
}

up() {
    packages
    down
    DATA=$(mktemp -d /var/tmp/lantalk.XXXXXX)
    identity
    for host in "${HOSTS[@]}"; do
        ip netns add "$host"
        ip -n "$host" link set lo up
    done
    # LAN-B is a direct cable, LAN-A is a switch with three ports.
    cable lt-r1 lanb lt-b eth0
    cable lt-r1 lana lt-switch port1
    cable lt-server eth0 lt-switch port2
    cable lt-a eth0 lt-switch port3
    cable lt-r1 wan lt-outside eth0
    ip -n lt-switch link add switch type bridge
    ip -n lt-switch link set switch up
    for port in port1 port2 port3; do ip -n lt-switch link set "$port" master switch up; done
    # Real checksums and packet sizes in the captures.
    for end in lt-r1:lana lt-r1:lanb lt-r1:wan lt-server:eth0 lt-a:eth0 lt-b:eth0; do
        ip netns exec "${end%:*}" ethtool -K "${end#*:}" tx off gso off gro off tso off >/dev/null 2>&1 || true
    done
    ip -n lt-b link set eth0 address "$MAC_B"

    r1 sysctl -qw net.ipv4.ip_forward=1
    ip -n lt-r1 addr add "$R1_LANB/27" broadcast + dev lanb
    ip -n lt-r1 addr add "$R1_LANA/28" broadcast + dev lana
    ip -n lt-server addr add "$SERVER/28" broadcast + dev eth0
    ip -n lt-a addr add "$NET.35/28" broadcast + dev eth0
    ip -n lt-outside addr add "$OUTSIDE/24" dev eth0
    ip -n lt-r1 link set lanb up
    ip -n lt-r1 link set lana up
    for host in lt-server lt-a lt-b lt-outside; do ip -n "$host" link set eth0 up; done
    ip -n lt-server route add default via "$R1_LANA"
    ip -n lt-a route add "$NET.0/27" via "$R1_LANA"

    cat > "$DATA/dnsmasq.conf" <<CONF
port=0
interface=lanb
bind-dynamic
dhcp-authoritative
dhcp-range=$NET.3,$NET.30,255.255.255.224,1h
dhcp-host=$MAC_B,$CLIENT_B
dhcp-option=option:router,$R1_LANB
dhcp-leasefile=$DATA/leases
log-dhcp
CONF
    background lt-r1 dhcp-server dnsmasq --keep-in-foreground --user=root --log-facility=- --conf-file="$DATA/dnsmasq.conf"
    wait_for dhcp-server "DHCP, sockets bound"
    lease
    background lt-server chat-server python3 -u -m server.main lab/out/server/one-laptop.json
    wait_for chat-server Listening
    background lt-r1 discovery-r1 python3 -u -m server.discovery lab/out/r1.json
    background lt-a peer python3 -u -m lab.peer lab/out/client/laptop-a.json --password "$(<lab/out/test-password)"
    wait_for peer Ready
    echo "The lab is up."
}

lease() {
    chmod +x lab/udhcpc.sh    # ZIP files do not keep this.
    b busybox udhcpc -i eth0 -n -q -t 5 -s "$PWD/lab/udhcpc.sh" 2>&1
    ip -n lt-b -4 addr show dev eth0 | grep -q "$CLIENT_B/27" || die "Client B got no address from R1."
}

capture() {      # capture NAME [snaplen] [wan]; stop with end_capture
    rm -f "captures/$1-lanb.pcap" "captures/$1-lana.pcap" "captures/$1-wan.pcap"
    ip netns exec lt-r1 bash lab/capture.sh "$@" > lab/out/capture.log 2>&1 &
    CAPTURE=$!
    sleep 2
}
end_capture() {
    sleep 1
    # Ends the tcpdumps in R1. The capture script then finishes by itself.
    ip netns pids lt-r1 | while read -r pid; do
        [[ $(cat "/proc/$pid/comm" 2>/dev/null) != tcpdump ]] || kill -INT "$pid"
    done
    wait "$CAPTURE" || true
}

show() { echo; echo "[$1] \$ ${*:2}"; ip netns exec "lt-$1" "${@:2}" 2>&1 || true; }
note() { echo; echo "== $* =="; }

evidence() {
    mkdir -p "$RESULTS" captures
    [[ -e /run/netns/lt-r1 ]] || die "Run 'bash lab/onelaptop.sh up' first."
    bash lab/onelaptop.sh _routing 2>&1 | tee "$RESULTS/1-routing.txt"
    bash lab/onelaptop.sh _dhcp 2>&1 | tee "$RESULTS/2-dhcp.txt"
    bash lab/onelaptop.sh _session 2>&1 | tee "$RESULTS/3-tls-chat-file.txt"
    bash lab/onelaptop.sh _discovery 2>&1 | tee "$RESULTS/4-discovery-retry.txt"
    bash lab/onelaptop.sh _nat 2>&1 | tee "$RESULTS/5-nat.txt"
    bash lab/onelaptop.sh _rates 2>&1 | tee "$RESULTS/6-link-rates.txt"
}

_routing() {
    echo "Environment: $ENVIRONMENT, $(uname -r), $(date --iso-8601=seconds)"
    for host in r1 server a b; do
        show "$host" ip -br -4 address
        show "$host" ip route
    done
    show r1 sysctl net.ipv4.ip_forward
    show b traceroute -n "$SERVER"
    show a traceroute -n "$CLIENT_B"
    note "TTL is one lower after crossing R1"
    show b ping -c 2 "$SERVER"
    show a ping -c 2 "$SERVER"
    show r1 ip neigh
}

_dhcp() {
    capture dhcp
    # udhcpc starts without a lease, so all four messages appear.
    lease
    end_capture
    ip netns exec lt-r1 tcpdump -v -nr captures/dhcp-lanb.pcap 'udp port 67 or udp port 68' 2>/dev/null |
        grep -E 'BOOTP|DHCP-Message|Subnet-Mask|Default-Gateway|Your-IP'
    grep -E 'DHCP(DISCOVER|OFFER|REQUEST|ACK)' lab/out/dhcp-server.log | tail -4
}

_session() {
    capture session
    ip -n lt-b neigh flush all
    ip -n lt-r1 neigh flush all
    note "Right server accepted, wrong identities rejected"
    b python3 -m lab.check_tls
    note "Chat and file session"
    b python3 -m lab.demo lab/out/client/laptop-b.json --password "$(<lab/out/test-password)"
    end_capture
    note "The same first SYN on both sides of R1: MAC addresses and TTL change, IP addresses do not"
    for side in lanb lana; do
        echo "[$side]"
        r1 tcpdump -e -v -c 1 -nr "captures/session-$side.pcap" "tcp dst port $TCP_PORT and tcp[tcpflags] & tcp-syn != 0" 2>/dev/null
    done
}

_discovery() {
    note "Normal discovery from LAN-B, answered by R1"
    b python3 -m client.discovery lab/out/client/laptop-b.json
    note "Client B's firewall drops ANNOUNCE for the first 1.5 seconds"
    capture discovery
    b nft add table ip lantalk_drop
    b nft 'add chain ip lantalk_drop input { type filter hook input priority filter; }'
    b nft add rule ip lantalk_drop input udp sport "$UDP_PORT" counter drop
    b python3 -m client.discovery lab/out/client/laptop-b.json &
    local client=$!
    sleep 1.5
    b nft list table ip lantalk_drop
    b nft delete table ip lantalk_drop
    wait "$client" || true
    end_capture
    note "DISCOVER and ANNOUNCE as seen on R1. A repeated nonce is a retry"
    r1 tcpdump -tttt -A -nr captures/discovery-lanb.pcap "udp port $UDP_PORT" 2>/dev/null
    note "On LAN-A: nothing, because R1 does not forward broadcasts"
    r1 tcpdump -nr captures/discovery-lana.pcap "udp port $UDP_PORT and host $CLIENT_B" 2>/dev/null
}

_nat() {
    note "Uplink off: the outside host is unreachable, LANTalk's server is not"
    show b ping -c 1 -W 1 "$OUTSIDE"
    show b ping -c 1 -W 1 "$SERVER"
    note "Uplink on, masquerading only there"
    ip -n lt-r1 link set wan up
    ip -n lt-r1 addr replace "$UPLINK/24" dev wan
    ip -n lt-r1 route replace default via "$OUTSIDE"
    r1 nft add table ip lantalk_nat
    r1 nft 'add chain ip lantalk_nat postrouting { type nat hook postrouting priority srcnat; }'
    r1 nft add rule ip lantalk_nat postrouting ip saddr "$NET.0/24" oifname wan counter masquerade
    capture nat 0 wan
    show b ping -c 3 "$OUTSIDE"
    end_capture
    r1 nft list table ip lantalk_nat
    for side in lanb wan; do
        echo "[$side] source address of the same pings"
        r1 tcpdump -nr "captures/nat-$side.pcap" icmp 2>/dev/null
    done
    r1 nft delete table ip lantalk_nat
    ip -n lt-r1 link set wan down
    note "NAT removed and uplink off again"
}

_rates() {
    background lt-server linkrate python3 -u -m lab.linkrate serve
    wait_for linkrate Listening
    b python3 -m lab.linkrate "$ENVIRONMENT: client B to server through R1"
    a python3 -m lab.linkrate "$ENVIRONMENT: client A to server on the same LAN"
    ip netns pids lt-server | while read -r pid; do
        ! tr '\0' ' ' < "/proc/$pid/cmdline" | grep -q lab.linkrate || kill "$pid"
    done
}

run_trials() {   # run_trials FOLDER [--quick]
    [[ -e /run/netns/lt-r1 ]] || die "Run 'bash lab/onelaptop.sh up' first."
    b python3 -u -m lab.trial lab/out/client/laptop-b.json "$1" --environment "$ENVIRONMENT" \
        --password "$(<lab/out/test-password)" \
        --r1-command "ip netns exec lt-r1 bash lab/impair.sh" "${@:2}"
    cp lab/out/impair.log "$1/r1-conditions.txt"
}

# When run with sudo, hand the results back to the normal user.
trap '[[ -z ${SUDO_USER:-} ]] || chown -R "$SUDO_USER" lab/out lab/results captures 2>/dev/null || true' EXIT
need_root
case ${1:-} in
up|down|evidence|_routing|_dhcp|_session|_discovery|_nat|_rates) "$1" ;;
trials) run_trials "$RESULTS/trials" ;;
practice) run_trials "$RESULTS/practice" --quick ;;
all)
    up
    evidence
    run_trials "$RESULTS/trials"
    down
    echo "Finished. Now make the plots: python -m lab.report $RESULTS/trials" ;;
*) die "Usage: bash lab/onelaptop.sh all|up|evidence|trials|practice|down" ;;
esac
