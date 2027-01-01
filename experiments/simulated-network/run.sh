set -e
cd /tmp/w/app; W=/tmp/w/emu; O=$W/out; rm -rf $O $W/st; mkdir -p $O $W/st; PY=/tmp/w/v/bin/python
bash $W/net.sh
$PY -c "from server.devcert import generate; generate('$W/st/keys')"
cat > $W/st/srv.json <<J
{"server_address":"10.1.9.34","tcp_port":5050,"udp_port":5051,"database":"$W/st/run.db","tls_server_name":"localhost","certificate":"$W/st/keys/server.crt","private_key":"$W/st/keys/server.key","ca_certificate":"$W/st/keys/ca.crt"}
J
sed 's/"server_address"/"discovery_address":"10.1.9.31","server_address"/' $W/st/srv.json > $W/st/b.json
sed 's/"udp_port"/"discovery_network":"10.1.9.0\/27","udp_port"/' $W/st/srv.json > $W/st/r1.json
X="ip netns exec"
{ for n in b r1 srv; do echo "\$ ($n) ip -br addr; ip route"; $X $n ip -br addr; $X $n ip route; done
  echo '$ (b) ping -c 3 10.1.9.34'; $X b ping -c3 10.1.9.34; echo '$ (b) traceroute -n 10.1.9.34'; $X b traceroute -n 10.1.9.34; } > $O/routes.txt 2>&1
$X srv $PY -m server.main $W/st/srv.json > $W/st/srv.log 2>&1 & SP=$!
sleep 2
for n in b r1 srv; do ip -n $n neigh flush all; done
$X b tcpdump -U -i eth0 -w $O/lan-b.pcap 2>/dev/null & T1=$!
$X r1 tcpdump -U -i lanA -w $O/lan-a.pcap 2>/dev/null & T2=$!
sleep 1
$X b $PY -m client.discovery $W/st/b.json > $O/discovery.txt & D=$!
sleep 1.5
$X r1 $PY -m server.discovery $W/st/r1.json > /dev/null & RP=$!
wait $D
$X b $PY - <<P
import sys,threading,time
sys.path.insert(0,"/tmp/w/app")
from client import presence; from client.network import Client; from shared.tls import load_config
c=Client(load_config("$W/st/b.json")); c.register("capture_b","emulated-pass-1234"); r=c.login("capture_b","emulated-pass-1234")
s=threading.Event(); out=[]
threading.Thread(target=presence.run,args=(("10.1.9.34",5051),r["session_id"],out.append,s,1),daemon=True).start()
time.sleep(2.5); s.set(); c.ping(); c.receive(); print("presence",out[:1],"ping_ms",c.last_rtt_ms, c.sock.version(), c.sock.cipher()); c.logout()
P
sleep 1; kill $T1 $T2 $RP
echo CAPTURE_DONE
$X r1 tc qdisc add dev lanA root tbf rate 5mbit burst 16kb latency 200ms
$X r1 tc qdisc show dev lanA > $O/qdisc.txt
head -c 10485760 /dev/urandom > $W/st/file10.bin
for run in 1 2 3; do for cond in chat file filedefault; do
  kill $SP; wait $SP || true; rm -f $W/st/run.db*
  if [ $cond = filedefault ]; then
    $X srv $PY -c "
import sys; import shared.tls; shared.tls.limit_buffers=lambda s:None
import server.main as m; m.limit_buffers=lambda s:None; sys.argv=['x','$W/st/srv.json']; m.main()" > $W/st/srv.log 2>&1 & SP=$!
    EX=--default-buffers
  else $X srv $PY -m server.main $W/st/srv.json > $W/st/srv.log 2>&1 & SP=$!; EX=; fi
  sleep 2; F=$W/st/file10.bin; [ $cond = chat ] && F=-
  mkfifo $W/st/p 2>/dev/null || true
  $X a $PY $W/node.py $W/st/srv.json client_a recv $O/a-$cond-$run - $EX < <(sleep 200) > $W/st/a.log 2>&1 & A=$!
  sleep 3
  timeout 180 $X b $PY $W/node.py $W/st/srv.json client_b send $O/$cond-$run.csv $F $EX > $W/st/b.log 2>&1 || cat $W/st/b.log
  grep ended $W/st/b.log $W/st/a.log || true
  kill $A; echo "done $cond $run $(cat $O/$cond-$run.csv.json)"
done; done
kill $SP; echo ALL_DONE
