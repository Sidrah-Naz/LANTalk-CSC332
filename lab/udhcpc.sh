#!/bin/sh
# Applies the DHCP answer inside the client B namespace (called by udhcpc).
# shellcheck disable=SC2154
case $1 in
deconfig) ip addr flush dev "$interface" ;;
bound|renew)
    ip addr replace "$ip/$mask" dev "$interface"
    ip route replace default via "$router" ;;
esac
