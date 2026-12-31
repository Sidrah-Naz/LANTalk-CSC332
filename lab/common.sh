# Sourced by the lab scripts. Loads lab.conf and derives the addresses.
# shellcheck shell=bash disable=SC2034
set -euo pipefail
LAB_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
die() { echo "ERROR: $*" >&2; exit 1; }

# tr removes Windows line endings in case the file was edited there.
# shellcheck disable=SC1090
source <(tr -d '\r' < "$LAB_DIR/lab.conf")

# onelaptop.sh runs R1 as a network namespace with these adapter names.
if [[ -n ${LANTALK_ONE_LAPTOP:-} ]]; then
    LANB_IF=lanb LANA_IF=lana WAN_IF=wan
fi

[[ $G =~ ^[0-9]{1,3}$ ]] && ((10#$G <= 255)) || die "Set G in lab/lab.conf to your group number (0 to 255)."
NET="10.1.$((10#$G))"
R1_LANB=$NET.1       # gateway of LAN-B, 10.1.G.0/27
R1_LANA=$NET.33      # gateway of LAN-A, 10.1.G.32/28
SERVER=$NET.34
CLIENT_B=$NET.2

need_root() { ((EUID == 0)) || die "Run this with sudo."; }
need_if() { [[ -e /sys/class/net/$1 ]] || die "No adapter named $1. Check 'ip -br link' and fix lab/lab.conf."; }
