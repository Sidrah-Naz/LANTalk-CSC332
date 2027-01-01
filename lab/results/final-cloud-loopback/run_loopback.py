#!/usr/bin/env python3
"""Real cloud loopback app exercise. No packet capture is synthesized."""
from contextlib import closing
from pathlib import Path
import json, platform, secrets, ssl, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from client.discovery import discover
from client.network import Client
from shared.tls import connect_tls
from server.devcert import generate

OUT = Path(sys.argv[1]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
print('UTC start:', datetime.now(timezone.utc).isoformat(), flush=True)
print('Source commit:', subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip(), flush=True)
print('Python:', sys.version, 'Host:', platform.platform(), flush=True)
with tempfile.TemporaryDirectory(prefix='lantalk-loopback-') as temp:
    root = Path(temp)
    keys = root / 'keys'
    generate(keys)
    config = json.loads(Path('config/example.json').read_text())
    config.update(server_address='127.0.0.1', discovery_address='127.0.0.1', tcp_port=0, udp_port=0,
                  database=str(root/'test.sqlite3'), certificate=str(keys/'server.crt'),
                  private_key=str(keys/'server.key'), ca_certificate=str(keys/'ca.crt'))
    server_cfg = root/'server.json'
    server_cfg.write_text(json.dumps(config))
    password = secrets.token_urlsafe(18)  # generated test credential; never exported to evidence
    with (OUT/'server.log').open('w') as server_log:
        server = subprocess.Popen([sys.executable,'-u','-m','server.main',str(server_cfg)], stdout=subprocess.PIPE,
                                  stderr=server_log, text=True)
        peer = None
        try:
            listening = server.stdout.readline().strip(); discovery = server.stdout.readline().strip()
            print('Server:', listening, '\nUDP listener:', discovery, flush=True)
            assert listening.startswith('Listening ') and discovery.startswith('Discovery ')
            config['tcp_port'] = int(listening.split()[-1]); config['udp_port'] = int(discovery.split()[-1]);
            cfg = root/'client.json'; cfg.write_text(json.dumps(config))
            reply = discover(config)
            assert reply and reply['tcp_port']==config['tcp_port'] and reply['udp_port']==config['udp_port']
            print('UDP discovery returned matching local endpoint:', {k:v for k,v in reply.items() if k!='nonce'}, flush=True)
            with closing(connect_tls(config)) as sock:
                print('Real TCP socket endpoints:', sock.getsockname(), '->', sock.getpeername(), flush=True)
                print('Negotiated:', sock.version(), sock.cipher(), flush=True)
            try:
                with closing(connect_tls(config | {'tls_server_name':'wrong.invalid'})):
                    raise AssertionError('Untrusted identity was accepted')
            except ssl.SSLCertVerificationError as exc:
                print('Intentional wrong TLS name rejected:', exc.verify_message, flush=True)
            with (OUT/'receiver.log').open('w') as peer_log:
                peer = subprocess.Popen([sys.executable,'-u','-m','lab.peer',str(cfg),'--password',password],
                                        stdout=peer_log, stderr=subprocess.STDOUT, text=True)
                deadline=time.monotonic()+20
                while 'Ready as' not in (OUT/'receiver.log').read_text():
                    assert peer.poll() is None, 'Receiver exited unexpectedly'
                    if time.monotonic() > deadline: raise TimeoutError('Receiver did not sign in')
                    time.sleep(.1)
                print('Receiver started; sender executes existing lab.demo', flush=True)
                result = subprocess.run([sys.executable,'-u','-m','lab.demo',str(cfg),'--password',password],
                                        text=True, capture_output=True, timeout=50)
                (OUT/'sender.log').write_text(result.stdout + result.stderr)
                print(result.stdout, end='', flush=True)
                assert result.returncode==0 and 'File verified' in result.stdout, result.stderr
                text=(OUT/'receiver.log').read_text()
                assert 'Verified' in text and '200000 bytes' in text, text
                print('Receiver independently confirmed 200000 bytes and matching SHA-256.', flush=True)
                # A normal authenticated probe on a separate connection.
                client=Client(config)
                try:
                    assert client.register('evidence_probe',password)['type']=='REGISTER_OK'
                    assert client.login('evidence_probe',password)['type']=='LOGIN_OK'
                    client.ping()
                    pong=client.receive()
                    assert pong['type']=='PONG' and client.last_rtt_ms is not None
                    print('Authenticated PING/PONG response received. One observed RTT (not a benchmark):', round(client.last_rtt_ms,3), 'ms', flush=True)
                    client.logout()
                finally:
                    client.close()
        finally:
            if peer and peer.poll() is None:
                peer.terminate(); peer.wait(timeout=8)
            if server.poll() is None:
                server.terminate(); server.wait(timeout=10)
            print('Server shutdown return code:', server.returncode, flush=True)
            assert server.returncode==0
print('UTC end:', datetime.now(timezone.utc).isoformat(), flush=True)
print('RESULT: real cloud loopback operations passed; no IP/TCP packet capture.', flush=True)
