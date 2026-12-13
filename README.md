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

The selected extensions will be documented when the final project proposal is added.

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

## Individual responsibilities

Sidrah Naz owns the repository and contributes to the project. Fatimah Adeel contributes to the project. The agreed development ownership and weekly milestones belong in the work division document.

## Project documents

- Work division — expected at `WORK_DIVISION.md`.
- Final proposal — expected at `docs/Project_Proposal.pdf`.

## Development status

Proposal stage. This repository contains the project overview and directory structure. Application implementation is planned.
