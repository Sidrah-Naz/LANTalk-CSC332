# LANTalk: Fatimah Adeel's part

Discovery, live contacts, file sharing and the routed LAN for LANTalk, a Python chat and file-sharing app for a private network. Sidrah Naz built the accounts, TLS sessions, chat, history and the first version of the window.

[How it works](docs/LAN_FEATURES.md) · [Protocol](docs/protocol.md) · [Router lab](lab/README.md) · [AI declaration](docs/AI_DECLARATION_FATIMAH.md)

## Academic information

| Field | Details |
| --- | --- |
| Project | P2: Real-time chat and file-sharing system |
| Course | CSC-332 Computer Networks |
| Section | A |
| Semester | Fall 2026 |
| University | Beaconhouse National University |
| Member | Fatimah Adeel, F2025-0931 |
| Responsibility | Discovery, live contacts, file sharing and routed LAN |

**AI use:** Claude (Anthropic) wrote the code, tests and documents listed here at Fatimah's request. See the [AI declaration](docs/AI_DECLARATION_FATIMAH.md).

## What the proposal assigned, and its status

| Task | Result | Status on 31 December 2026 |
| --- | --- | --- |
| UDP discovery | The client broadcasts DISCOVER and retries every second, up to five times. **Find server** fills in the address | Done. Tested on Linux loopback |
| Online status and contacts | Heartbeat every five seconds. Users expire after three missed heartbeats | Done. Tested on Linux, and seen on one Windows laptop |
| File chunks and SHA-256 | 24 KiB numbered chunks. A file is saved only if its size and SHA-256 match | Done. Tested on Linux |
| File relay, send, receive, progress | Accept or decline, progress bar, cancel from either side | Done. Tested on Linux, and on one Windows laptop with small files only |
| R1 router, two LANs, DHCP, NAT | Setup scripts in `lab/` | Scripts written. **Real lab not run** |
| File impact, loss and delay tests | Test scripts in `lab/`. All measured in a simulated network | **Not measured on real laptops** |
| Routed, DHCP and NAT captures | Capture script in `lab/`. Captures from the simulated network | **No real captures yet** |
| Two-laptop demo recording | None | **Not done** |
| File and LAN analysis, plots | In the separate report, from simulated data | To repeat with real lab data |

Simulated result over a 5 Mbit/s link, three runs each: the mean time from sending a message to its delivery receipt was 2.9 ms with no file, 470 ms during a 10 MiB file, and 1,383 ms during the file without the 128 KiB buffer limit. The data is in [experiments/simulated-network](experiments/simulated-network/README.md).

The router scripts were also run on one emulated cloud machine. The mean delay was about 39 ms with no loss, 71 ms with 5% loss, 105 ms with 10% loss and 124 ms with 50 ms added delay. That machine is slower, so do not compare these times with the ones above. The output, captures and plots are in [lab/results/simulated](lab/results/simulated/README.md).

## Files

These files are not a complete program. They need the full LANTalk project, in the same folders.

### New files

| Path | Purpose |
| --- | --- |
| server/discovery.py | Answers DISCOVER and HEARTBEAT. Also runs alone on R1 |
| server/files.py | Rules for relaying a file between two users |
| client/discovery.py | Finds the server by broadcast |
| client/presence.py | Sends heartbeats and receives the online list |
| client/transfers.py | Sends, receives and verifies files |
| shared/fairlock.py | Lets chat take its turn between file chunks |
| shared/safetls.py | Lets one thread read a TLS connection while another writes |
| tests/ | test_discovery.py, test_presence.py, test_files.py, test_desktop_files.py, test_lab.py |
| lab/ | Setup, capture and measurement scripts for the routed lab. Simulated results in results/simulated/ |
| experiments/simulated-network/ | Simulated measurements and captures |
| docs/ | LAN_FEATURES.md, AI_DECLARATION_FATIMAH.md, two screenshots in evidence/ |

### Changed versions of Sidrah's files

| Path | Change |
| --- | --- |
| server/main.py | Starts discovery, keeps the online list, relays files |
| client/gui.py | Find server button, ONLINE list, file controls |
| client/desktop_session.py | Starts heartbeats and routes file messages |
| client/network.py | Uses FairLock |
| shared/protocol.py | Adds the 100 MiB file limit |
| shared/tls.py | Uses SafeSSLSocket and small socket buffers |
| tests/test_server.py | Uses a free UDP port |
| config/example.json, .gitignore | Adds discovery_address, ignores downloads/ |
| README.md, docs/ | Describes the new features and their status |

requirements.txt and pytest.ini are unchanged. No new package is needed.

## Run it

In the full project folder, follow **Development setup** in the main README. Then, in Windows PowerShell:

```powershell
$p = ".\.venv\Scripts\python.exe"
& $p -m server.devcert secrets
& $p -m server.main config/example.json
```

Create the certificate only once. In two more windows, run `.\.venv\Scripts\python.exe -m client.gui config/example.json`. Click **Find server**, sign in as two users, open a contact and click **Send file**. Received files are saved in `downloads/`.

## Test it

```powershell
& $p -m pytest -q tests/test_discovery.py tests/test_presence.py tests/test_files.py tests/test_desktop_files.py tests/test_lab.py
```

The whole project has 137 tests, and all pass on Linux. They have not been run on Windows since these features were added.

## Limits

- One transfer per user at a time, up to 100 MiB, with no resume.
- The receiver must be online.
- The server decrypts traffic, so it could read a file while relaying it.
- A forged UDP packet could show a wrong contact list. It cannot sign in or read chat.
