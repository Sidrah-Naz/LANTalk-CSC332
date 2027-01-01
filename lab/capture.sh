#!/usr/bin/env bash
# Capture both sides of R1 at once, then stop with Ctrl-C:
#   sudo bash lab/capture.sh chat          whole packets
#   sudo bash lab/capture.sh file 128      first 128 bytes of each, for big transfers
#   sudo bash lab/capture.sh nat 0 wan     also the uplink, for the NAT demonstration
source "$(dirname "$0")/common.sh"
need_root
name=${1:-} snap=${2:-0}
[[ $name =~ ^[A-Za-z0-9_-]+$ && $snap =~ ^[0-9]+$ ]] || die "Usage: sudo bash lab/capture.sh NAME [BYTES] [wan]"
out=$(dirname "$LAB_DIR")/captures
mkdir -p "$out"
sides=("lanb:$LANB_IF" "lana:$LANA_IF")
[[ ${3:-} == wan ]] && sides+=("wan:$WAN_IF")
for side in "${sides[@]}"; do
    file=$out/$name-${side%%:*}.pcap
    [[ ! -e $file ]] || die "$file exists. Choose another name so that no evidence is overwritten."
done
trap : INT TERM   # Ctrl-C ends the tcpdumps, then this script finishes normally.
pids=()
for side in "${sides[@]}"; do
    # SSH is left out so that your own terminal does not fill the capture.
    tcpdump -U -n -Z root -s "$snap" -i "${side#*:}" -w "$out/$name-${side%%:*}.pcap" 'not tcp port 22' &
    pids+=($!)
done
echo "Capturing. Press Ctrl-C to stop."
wait || true
kill -INT "${pids[@]}" 2>/dev/null || true
wait || true
[[ -z ${SUDO_USER:-} ]] || chown "$SUDO_USER" "$out/$name"-*.pcap
ls -l "$out/$name"-*.pcap
