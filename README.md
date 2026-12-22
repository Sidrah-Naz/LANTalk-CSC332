# LANTalk

Python socket chat for a private LAN. Two Tk clients can exchange private and group messages over verified TLS, retrieve history and receive missed messages. File sharing, discovery and live contacts await integration.

[Architecture](docs/ARCHITECTURE.md) · [Protocol](docs/protocol.md) · [Requirements and evidence](docs/REQUIREMENTS_MATRIX.md) · [Teammate handover](docs/TEAMMATE_HANDOVER.md) · [Experiments](experiments/README.md)

## Academic information

| Field | Details |
| --- | --- |
| Project | P2 — Real-time chat and file-sharing system |
| Course | CSC-332 Computer Networks |
| Section | A |
| Semester | Fall 2026 |
| University | Beaconhouse National University |

## Team

| Team member | Student ID | Role |
| --- | --- | --- |
| Sidrah Naz | F2024-1268 | Repository owner and project contributor |
| Fatimah Adeel | F2025-0931 | Project contributor |

## Selected extensions

The proposal selects TLS with server identity verification, plus typing indicators and read receipts with measured display delay.

## Technology stack

| Technology | Role |
| --- | --- |
| Python sockets | Network programming |
| TCP / UDP | TLS chat / reserved discovery and presence schemas |
| TLS | Encrypted connections |
| SQLite | Local data storage |

## Repository structure

| Path | Purpose |
| --- | --- |
| server/ | Server-side code |
| client/ | Client-side code |
| shared/ | Shared protocol definitions and utilities |
| tests/ | Automated tests |
| config/ | Configuration examples and defaults |
| experiments/ | Networking experiments and results |
| captures/ | Packet capture samples |
| docs/ | Contracts, audit and handover |

## Development setup

Install Git and OpenSSL 3 (openssl on PATH) before testing. Clone with `git clone https://github.com/Sidrah-Naz/LANTalk-CSC332.git` and enter `LANTalk-CSC332`. Use Python 3.12 (cloud) or 3.14.3 (Windows) with Tk and venv. On Linux install the matching python3-tk
and python3-venv packages if missing. On Windows include Tcl/Tk in Python setup.
From the repository root run the block for your system.

Linux

```sh
python3 -m venv .venv
. .venv/bin/activate
```

Windows PowerShell

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Then run on either system

```sh
python -m pip install -r requirements.txt
python -m pip check
python -m pytest -q
```

On headless Linux use `xvfb-run -a python -m pytest -q` with Xvfb and xauth.
Without a display the window check skips. Socket checks use loopback and
OS-assigned ports unless SMOKE_PORT specifies an available port.

The [configuration example](config/example.json) uses development values.
Reserve config/local.json for local overrides. Resolve relative paths from
the repository root with pathlib. Keep keys under secrets/ and distribute
only public trust material. The example paths match the development certificate generator.

See the [framing and protocol reference](docs/protocol.md) and [work plan](docs/work-plan.md).

The submitted proposal is held outside this repository. See the requirements matrix for evidence limits.

## TLS account server

From the repository root in the activated environment, with OpenSSL 3 on PATH,
run these commands for the first local trial.

```sh
python -m server.devcert secrets
python -m server.main config/example.json
```

The generator requires a new directory to avoid replacing keys. It creates
a 30-day localhost leaf and public test CA, then discards the signing key.
Keep server.key private and restrict access to the server account. For renewal
use a new directory under secrets and update all three paths in config/local.json.
Restart with just the second command and the chosen configuration. Stop with
Ctrl+C. Run the README test command separately. Integration tests start their
own server processes on temporary ports and databases.

Use shared.tls.load_config and connect_tls for Python clients. The TCP address
selects the destination and optional bind_address overrides the server listener.
The client checks the chain against ca_certificate and the certificate SAN
against tls_server_name. TLS 1.2 or newer is required. For the routed demo issue
a fresh server certificate with the assigned DNS name or IP in its matching SAN
type. Set tls_server_name to that exact identity and server_address to the
reachable endpoint. Provision only the public CA on clients over a trusted
channel. Keep the trusted identity independent of UDP discovery.

### Session rules

- Register with a case-sensitive username of 3–32 ASCII letters, digits or
  underscores and a nonblank password of 12–128 characters. Login separately.
  Use temporary lab credentials. Never commit credentials or log request bodies.
- PBKDF2-HMAC-SHA256 uses the [OWASP work factor](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#pbkdf2)
  of 600,000 iterations to slow offline guesses. Each account stores its own
  round count, random 16-byte salt and 32-byte digest. Verification uses a
  constant-time comparison. Unknown users incur the same derivation cost.
- Each TLS worker owns its SQLite connection. Uniqueness is enforced during
  insertion. WAL permits readers during writes. Existing tables survive startup.
  Messages and per-recipient delivery rows commit together.
- One active connection per username. A registry lock protects login and cleanup.
  A separate send lock serializes frames. The random 256-bit session label
  cannot authorize another connection. LOGOUT closes the stream. Disconnects
  also remove the session. Authenticated PING returns PONG. See docs/protocol.md for chat and history.
- The lab server caps connections at 64 and closes after five failed account
  requests per connection. Handshake timeout is 10 seconds. Socket inactivity
  limits are 60 seconds before login and 300 afterwards. These limits do not
  prevent repeated reconnections. Keep the server on a private lab network.

## Desktop client

From the repository root use the Python environment described above. Install
Tk and OpenSSL 3 with the openssl command on PATH. For a fresh checkout run
the certificate command once, then start the server. Leave that terminal
open. Run the client command in each of two additional terminals.

| Step | Linux | Windows PowerShell |
| --- | --- | --- |
| Certificates | `.venv/bin/python -m server.devcert secrets` | `.venv\Scripts\python.exe -m server.devcert secrets` |
| Server | `.venv/bin/python -m server.main config/example.json` | `.venv\Scripts\python.exe -m server.main config/example.json` |
| Client | `.venv/bin/python -m client.gui config/example.json` | `.venv\Scripts\python.exe -m client.gui config/example.json` |

In VS Code open the checkout folder, select the .venv interpreter and use
the integrated terminals. Use config/local.json for a different deployment.
The address and port fields change only the connection destination. CA and
server name validation stay enabled.

Create two separate accounts. Sign in, enter the other username and choose
Private chat. Enter the same group name on both sides and use Join or create
group. Press Enter to send. Load earlier requests the previous history page.
The sidebar lists conversations opened or received during this login.
Group delivery indicates at least one recipient acknowledged. History marks
older outgoing messages whose current receipt state was not supplied.
Sign out with Log out. Sign back in to see pending messages.

Each login has a fresh Session. One worker connects and processes outgoing
commands, another receives frames. Tk polls the event queue every 30 ms.
Future discovery can populate the address fields. The sidebar extensions
frame is reserved for contacts and presence. File controls can use the same
command queue and send lock. These integrations are pending.

### Windows desktop preview

![Private conversation with measured connection details](docs/evidence/private.png)

[Sign in](docs/evidence/signin.png) · [Registration](docs/evidence/register.png) · [Group conversation](docs/evidence/group.png) · [Offline replay](docs/evidence/replay.png)

These are individual Tk windows from a Windows loopback test with two clients and a separate TLS server. The temporary test port changes on each run. Use your configuration when connecting. Click **Connection** to see the TCP peer, negotiated TLS version, verified server name and last measured application PING round trip. A network peer requires independent routing evidence.

Private and group lists are separate. A dot marks unread conversations. Each conversation keeps its own draft for this session. Scroll over the feed and use **Load earlier** for older pages. Messages wrap as the window changes size. After a failed sign-in, check the inline error, correct the endpoint or trust configuration and re-enter the password.

Optional evidence capture uses a fresh directory named by LANTALK_CAPTURE. On Windows, run tests/test_desktop.py with Pillow 11.2.1 or newer for individual window capture. On Linux use ImageMagick import on a dedicated Xvfb display only. Leave the variable unset during ordinary tests. No application dependency was added.
