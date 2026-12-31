#!/usr/bin/env bash
# Shape traffic leaving R1 toward the server (LAN-A). One condition at a time:
#   sudo bash lab/impair.sh cap 5     limit to 5 Mbit/s
#   sudo bash lab/impair.sh loss 10   drop 10% of packets at random
#   sudo bash lab/impair.sh delay 50  add 50 ms
#   sudo bash lab/impair.sh clear     back to normal
#   sudo bash lab/impair.sh status    show the counters
# The return direction stays clean. Each change and its counters go to
# lab/out/impair.log as evidence.
source "$(dirname "$0")/common.sh"
need_root
need_if "$LANA_IF"
mkdir -p "$LAB_DIR/out"
LOG=$LAB_DIR/out/impair.log
note() { { echo "--- $(date --iso-8601=seconds) $*"; tc -s qdisc show dev "$LANA_IF"; } >> "$LOG"; }

mode=${1:-} value=${2:-}
case $mode in
status) tc -s qdisc show dev "$LANA_IF"; exit ;;
clear) value= ;;
cap|loss|delay) [[ $value =~ ^[0-9]+$ ]] || die "Give a whole number, for example: $mode 5" ;;
*) die "Usage: sudo bash lab/impair.sh cap|loss|delay NUMBER, or clear, or status" ;;
esac

# The counters of the condition that is ending belong to the evidence.
note "end of previous condition"
# Linux merges segments by default, and one drop would then remove several packets.
for i in "$LANA_IF" "$LANB_IF"; do
    ethtool -K "$i" gro off gso off tso off 2>/dev/null || true
done
tc qdisc del dev "$LANA_IF" root 2>/dev/null || true
case $mode in
cap) tc qdisc add dev "$LANA_IF" root tbf rate "${value}mbit" burst 16kb limit 64kb ;;
loss) tc qdisc add dev "$LANA_IF" root netem loss "$value%" ;;
delay) tc qdisc add dev "$LANA_IF" root netem delay "${value}ms" ;;
esac
note "start of $mode $value"
tc qdisc show dev "$LANA_IF"
echo "LABEL: $mode$value"
