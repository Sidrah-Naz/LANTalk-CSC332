# Fatimah’s integration handover

Status: steps 1 to 4 are implemented and tested on Linux loopback. See [the walkthrough](LAN_FEATURES.md). Step 5 still needs the two-laptop lab. The text below is the original handover.

Use [main](https://github.com/Sidrah-Naz/LANTalk-CSC332) and read [the audit](REQUIREMENTS_MATRIX.md), [architecture](ARCHITECTURE.md), [wire contract](protocol.md), [ownership](work-plan.md) and [experiment method](../experiments/README.md). Obtain the submitted proposal and instructor handout separately. Sidrah’s chat path is operational. UDP and file schemas exist, but their transports, workflows and UI remain yours.

## Establish a working baseline

Clone once. For an existing checkout inspect status, remote and history first. Fetch origin and use only a clean fast-forward on main. Stop on divergence. Configure your own repository-local author and verify both Git identities. Coordinate edits to shared files, inspect staged changes, run tests and make meaningful commits. Never force-push or commit runtime data.

Use Python with Tk, Git and OpenSSL 3 on PATH. From the root in PowerShell:

```powershell
python -m venv .venv
$p = ".\.venv\Scripts\python.exe"
& $p -m pip install -r requirements.txt
& $p -m pip check
& $p -m pytest -q
& $p -m server.devcert secrets
& $p -m server.main config/example.json
```

Generate certificates once in a new location. In each of two other terminals run `.venv\Scripts\python.exe -m client.gui config/example.json`. Register distinct accounts and exchange a private message. See [README](../README.md) for Linux, renewal, history and group checks. Keep a local copy of the example as config/local.json for the lab.

## Integration order

1. **Discovery.** Add UDP I/O beside the TCP entry points. Use shared/protocol.py encode_message and decode_message with transport udp and the correct origin. Broadcast DISCOVER with a nonce, retry after one second and check the echoed ANNOUNCE. R1 must respond on LAN-B. Populate Desktop.host and port before authentication. Preserve manual fallback and configured TLS identity. Session.run enriches LOGIN_OK locally with peer and tls. Do not put those fields on the wire or infer routing from the network peer label.
2. **Presence.** After Client.login succeeds, use Client.username and session_id for correlation only. Agree on spoofing protection before deployment. Send HEARTBEAT every five seconds, replace snapshots with ONLINE_LIST and expire after three misses. Stop on logout and disconnect. Queue updates through client/desktop_session.py to Desktop.handle in client/gui.py. Use Desktop.extensions for contacts. Desktop.lists and list_ids represent private and group conversations only. Route contact clicks through the canonical private ID and Desktop.select. Keep Desktop.toggle_details independent of presence. TCP probes remain independent.
3. **Transfers.** Extend Handler.run_session in server/main.py explicitly. It currently rejects unavailable operations. Bind transfer IDs to authenticated participants and validate direction and state. Use Handler.send and Client.send on the existing TLS stream. Keep one reader and release the send lock between frames. Follow [FILE fields](protocol.md#fatimahs-integration-boundary). Require FILE_ACCEPT before ordered FILE_DATA chunks of at most 24 KiB raw. Verify count, size and SHA-256 before publishing a safe temporary file and replying FILE_OK. Reject unsafe names, duplicate offers and out-of-order data. Clean up on failure. Keep files out of chat history.
4. **Controls.** Use Desktop.file_controls below the composer for offer, accept, decline and byte progress controls. It is currently an empty frame. Feed Session.submit commands to worker methods and route received events through Session.listen. Keep file I/O from blocking Tk or the sole receiver. Never share SQLite connections between workers. Avoid network calls inside database or registry locks.
5. **Routed lab.** Confirm G. Use LAN-A 10.1.G.32/28 (R1 .33, server .34, client A .35) and LAN-B 10.1.G.0/27 (R1 .1, client B .2 reservation). Configure forwarding, static LAN-A and private DHCP on LAN-B. Test NAT separately with a third uplink, disconnected for the offline demo. Configure bind_address and server_address locally. Issue a matching DNS/IP SAN and set tls_server_name accordingly. Distribute only the trusted CA. The localhost generator cannot issue the routed identity.

## Acceptance

Add tests under tests/ for lost discovery replies, wrong nonces, stale contacts, reconnect, rejected offers, interruption, corruption, chunk boundaries and simultaneous chat. Verify cross-account isolation and certificate rejection. Run the complete suite and independent processes on both laptops. Preserve original captures under captures/ and measurements under experiments/. Follow the [joint checklist](REQUIREMENTS_MATRIX.md#joint-checklist). No live contacts, file progress, routed access or impairment results have been verified yet.

[Current desktop screenshots](../README.md#windows-desktop-preview) use disposable accounts. Create your own accounts and local keys. No external launcher, saved password or Sidrah-specific file is needed. Verify the existing render and diagnostics assertions in tests/test_desktop.py after extending the UI.
