# LANTalk

LANTalk is a planned real-time chat and file-sharing system for devices on the same local network. The project uses Python sockets to apply transport protocols, secure communication, and local persistence in a client-server application.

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

## Objectives

- Design a client-server system for real-time communication on a LAN.
- Apply TCP and UDP where appropriate and document the transport choices.
- Use TLS to protect supported connections and SQLite for local persistence.
- Test the implementation and document networking experiments and packet captures.

## Planned core features

- Exchange chat messages in real time between connected LAN clients.
- Transfer files between LAN clients.
- Document the application protocol and test communication across multiple clients.

## Selected extensions

The proposal selects TLS with server identity verification, plus typing indicators and read receipts with measured display delay.

## Technology stack

| Technology | Planned use |
| --- | --- |
| Python sockets | Network programming |
| TCP and UDP | Transport protocols |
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
| docs/ | Project proposal and supporting documentation |

## Development setup

Use Python 3.12 with Tk and venv. On Linux install the matching python3-tk
and python3-venv packages if missing. On Windows include Tcl/Tk in Python setup.
From the repository root run the block for your system.

Linux

```sh
python3 -m venv .venv
. .venv/bin/activate
```

Windows PowerShell

```powershell
py -3.12 -m venv .venv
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
only public trust material. Certificate paths are placeholders.

See the [framing and protocol reference](docs/protocol.md) and [work plan](docs/work-plan.md).

The proposed location for the final proposal is `docs/Project_Proposal.pdf`.
