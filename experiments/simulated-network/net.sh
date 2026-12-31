set -e
for n in srv sw a r1 b; do ip netns del $n 2>/dev/null || true; done
for n in srv sw a r1 b; do ip netns add $n; ip -n $n link set lo up; done
ip -n sw link add br0 type bridge; ip -n sw link set br0 up
for n in srv a r1; do ip link add v$n type veth peer name eth0 netns $n; ip link set v$n netns sw; ip -n sw link set v$n master br0 up; done
ip -n r1 link set eth0 name lanA
ip link add eth0 netns b type veth peer name lanB netns r1
ip -n srv addr add 10.1.9.34/28 broadcast + dev eth0; ip -n a addr add 10.1.9.35/28 broadcast + dev eth0
ip -n r1 addr add 10.1.9.33/28 broadcast + dev lanA; ip -n r1 addr add 10.1.9.1/27 broadcast + dev lanB
ip -n b addr add 10.1.9.2/27 broadcast + dev eth0
for p in "srv eth0" "a eth0" "r1 lanA" "r1 lanB" "b eth0"; do set -- $p; ip -n $1 link set $2 up; ip netns exec $1 ethtool -K $2 tso off gso off gro off 2>/dev/null || true; done
ip netns exec r1 sysctl -qw net.ipv4.ip_forward=1
for n in srv a; do ip -n $n route add default via 10.1.9.33; done; ip -n b route add default via 10.1.9.1
