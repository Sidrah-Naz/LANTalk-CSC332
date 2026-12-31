# LANTalk architecture

```mermaid
flowchart LR
  T[Tk Desktop] -->|commands| W[Session worker]
  W --> C[Client]
  C <-->|framed JSON over TLS| H[Handler per connection]
  C -->|single receiver| Q[Session events]
  Q -->|poll every 30 ms| T
  H --> A[accounts and chat]
  A --> D[(SQLite WAL)]
  H -->|route via session registry| P[Peer handler]
  H --> F[file relay rules]
  T -->|Find server| U[UDP discovery]
  U <-->|DISCOVER and ANNOUNCE| R[Responder on server or R1]
  C2[Presence thread] <-->|HEARTBEAT and ONLINE_LIST| R
  C2 --> Q
```

## Connection lifecycle

| State | Client | Server |
|---|---|---|
| Disconnected | Desktop.authenticate queues credentials | Server accepts a bounded connection |
| TLS | shared/tls.py checks CA and SAN | Handler completes handshake before account traffic |
| Signed out | REGISTER then separate LOGIN | Validate account fields, derive PBKDF2 hash and enforce one session per username |
| Signed in | Session.listen dispatches replies and unsolicited events | LOGIN_OK precedes replay. Handler.run_session checks message direction and state |
| Closing | Logout, failed probe or socket failure ends session | Remove registry entry, release connection and database resources |

The server terminates TLS and can read messages. SQLite stores chat text in plaintext. Protect the host and database backups. Password salts and iteration counts live alongside digests. The public session label does not confer authority. See [session limits](../README.md#session-rules).

## Write and delivery path

1. Client.message sends a stable ID. shared/framing.py reads the length and body in loops. shared/protocol.py rejects malformed or unexpected fields before dispatch.
2. Handler.chat_request calls server/chat.py. Each worker owns a SQLite connection. Accounts identify members. Conversations have membership rows. Messages record author, conversation, ID, text and time. Deliveries link messages to individual recipients and store delivery and read times.
3. The per-server chat_writer lock serializes store and receipt transactions, including BEGIN IMMEDIATE, without holding the lock over network writes. Group joins and account writes still rely on SQLite. A separate registry lock guards online sessions. Each handler serializes outgoing frames.
4. A successful commit precedes STORED and routing. Client.accept merges live and replay copies and acknowledges them. Private READ follows opening a non-history message. Group status reflects at least one acknowledgement. See [replay rules](protocol.md#reconnection-and-receipts).
5. Only Tk touches widgets. Desktop.render sorts by timestamp and ID, appends when existing IDs form a prefix, and rebuilds on a changed prefix or conversation. Receipt-only changes update labels without scrolling. Earlier pages move to the top. Live inserts can interleave with history.

## Discovery, presence and file threads

| Thread | Side | Job |
|---|---|---|
| Responder.run | Server and R1 | Answer DISCOVER. On the server also answer HEARTBEAT |
| discover | Client | Search without freezing Tk, then queue the result |
| presence.run | Client | Heartbeat every five seconds and queue each list |
| Transfer.run | Client | One per file. Reads or writes the disk and takes messages from its inbox |

Chat and files share one TLS connection. FairLock serves waiting threads in order, so a chat frame waits for at most one file chunk from the same process. SafeSSLSocket stops a reader and a writer from entering the TLS code at the same time. limit_buffers caps socket buffers at 128 KiB so little file data queues ahead of chat. The server stores no file data. Server.lock guards the sessions and the relay state and is released before any send. See [the walkthrough](LAN_FEATURES.md).

## Review boundary

The Stage 7B change kept TLS verification, frame formats, database schema, transaction scope and acknowledgement order. Paging, concurrent sends, replay, receipt validation and desktop tests cover the main paths. No dedicated assertion covers every scroll position or writer fairness. The client inbox and sidebar are temporary. See [measurement limitations](../experiments/README.md#windows-loopback).

## Desktop presentation and diagnostics

Desktop.sidebar groups session conversations by canonical prefix and maps each list index back to a conversation ID. Only a changed selection, unread set or conversation list repopulates the lists. Each Bubble draws its own background around native text labels. Appends retain existing cards. Receipt changes reflow just the affected card. Resizing rewraps labels without replacing the widgets. A peer append preserves a scrolled-back view. Sending locally follows the newest message.

Session.run adds the peer from getpeername and the negotiated TLS version to the local LOGIN_OK event after verification. These fields never enter a wire frame. The Connection panel displays the configured certificate identity. It labels only IP loopback as local, leaving other routes unverified. Client.ping starts a monotonic measurement before sending. Only a matching PONG updates last_rtt_ms. The first probe follows login and the next is scheduled every 60 seconds. This includes application scheduling and TCP/TLS handling. It is independent of UDP presence.
