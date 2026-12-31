#!/usr/bin/env bash
# Give the server VM its static LAN-A address. Run after switching its adapter
# to host-only: sudo bash lab/server-setup.sh
source "$(dirname "$0")/common.sh"
need_root
need_if "$SERVER_IF"
cat > /etc/netplan/90-lantalk.yaml <<CONF
network:
  version: 2
  ethernets:
    $SERVER_IF:
      dhcp4: false
      optional: true
      addresses: [$SERVER/28]
      routes:
        - to: default
          via: $R1_LANA
CONF
chmod 600 /etc/netplan/90-lantalk.yaml
netplan apply
sleep 2
ip -br -4 address show dev "$SERVER_IF"
ip route
