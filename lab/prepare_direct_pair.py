#!/usr/bin/env python3
"""Create a private two-device LANTalk demo identity, with actual-IP SAN.
Run from the project root: python prepare_direct_pair.py 192.168.1.100
Copy only secrets/direct-demo/client to the second laptop, never server/.
"""
import argparse
import ipaddress
import json
from pathlib import Path
import tempfile
from lab.prepare import openssl, make_ca, KEY, DAYS

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('server_ip', type=ipaddress.IPv4Address)
parser.add_argument('--tcp-port', type=int, default=5050)
parser.add_argument('--udp-port', type=int, default=5051)
args = parser.parse_args()
ip = str(args.server_ip)
if not (args.server_ip.is_private and not args.server_ip.is_unspecified
        and not args.server_ip.is_loopback and not args.server_ip.is_multicast):
    parser.error('Use your server laptop’s private LAN IPv4 address')
if not all(1 <= p <= 65535 for p in (args.tcp_port, args.udp_port)):
    parser.error('Ports must be 1–65535')
out = Path('secrets/direct-demo')
if out.exists():
    parser.error('secrets/direct-demo already exists. Move it away before issuing a new identity.')
server, client = out/'server', out/'client'
server.mkdir(parents=True, mode=0o700)
client.mkdir()
with tempfile.TemporaryDirectory() as temporary:
    temp = Path(temporary)
    make_ca(client/'ca.crt', temp/'ca.key', 'LANTalk Private LAN Demo CA')
    openssl(*KEY, '-subj', '/CN=LANTalk Private LAN Demo', '-keyout', server/'server.key', '-out', temp/'server.csr')
    (temp/'ext').write_text('basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n'
                            f'extendedKeyUsage=serverAuth\nsubjectAltName=IP:{ip}\n', encoding='ascii')
    openssl('x509','-req','-in',temp/'server.csr','-CA',client/'ca.crt','-CAkey',temp/'ca.key',
            '-set_serial','2','-days',DAYS,'-extfile',temp/'ext','-out',server/'server.crt')
common = dict(server_address=ip,tcp_port=args.tcp_port,udp_port=args.udp_port,tls_server_name=ip,
              ca_certificate=(client/'ca.crt').as_posix(),discovery_address='255.255.255.255')
server_config = common | dict(bind_address=ip,database=(server/'demo.sqlite3').as_posix(),
                              certificate=(server/'server.crt').as_posix(),private_key=(server/'server.key').as_posix())
(server/'server.json').write_text(json.dumps(server_config,indent=2)+'\n')
(client/'client.json').write_text(json.dumps(common,indent=2)+'\n')
print('Ready: certificate SAN =',ip)
print('Server: python -m server.main secrets/direct-demo/server/server.json')
print('Both clients: python -m client.gui secrets/direct-demo/client/client.json')
print('Copy ONLY secrets/direct-demo/client/ to the other laptop at the same path.')
