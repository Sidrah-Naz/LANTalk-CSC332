# LANTalk wire contract

The shared codec validates structure and direction. The server applies authentication and authorization after decoding. server/discovery.py, client/discovery.py and client/presence.py use the UDP messages. server/files.py and client/transfers.py use FILE_*.

Use send_message and receive_message with sender="client" or sender="server"
for the origin of each frame. Set the expected origin from the connection.
For UDP, encode_message and decode_message take transport="udp" and the
same sender argument (use server for R1 announcements).
Use smaller datagrams within the actual transport limit.

Both paths use the same schemas. Strict UTF-8 decoding precedes JSON parsing
to prevent automatic UTF-16 detection. Duplicate keys are checked before
dictionary conversion loses them. Floats and nonfinite numbers are forbidden.
Count encoded bytes because characters can occupy multiple bytes.

## Transport and failure policy

Use the endpoints in config/example.json or local overrides. Establish TLS
and check certificate trust and server name before credentials. One reader
per connection. Lock each complete send, releasing between file chunks.

Encode one JSON object as strict UTF-8. Prefix its byte count (1–65,536)
as four unsigned big-endian bytes. The prefix excludes itself.
send_frame takes encoded bytes. receive_frame returns exactly one body.
Validate before sending and after decoding. Never log raw credentials.

- Catch ProtocolError at the message boundary and inspect its code. Reject invalid lengths before reading a body.
  Zero means 400, over limit means 413. Close without resynchronizing.
- Catch EOFError on disconnect or truncation and OSError on timeout or I/O
  failure. Close that connection, release its state and never retry a partial
  write on the same stream. Set socket deadlines in the connection owner.
- Reject invalid UTF-8, malformed or deeply nested JSON, duplicate keys,
  nonfinite numbers, unknown types, extra/missing fields and wrong types.
  For a complete invalid body send one safe ERROR 400 if possible, then close.
  Never answer an ERROR with another ERROR. Drop invalid UDP silently.
- Check direction, login state, membership and message ownership separately.
  Use 401 for missing authentication and 403 for denied access.

## TCP vocabulary

Every row requires a string **type** matching its uppercase name. Other
listed fields are required unless marked ?. IDs, names and nonces are
nonempty strings up to 128 UTF-8 bytes. Text and passwords are nonempty
strings within the frame budget. Integers exclude booleans. C means client,
S means server. Session authority stays on the authenticated TLS connection.

| Type | Other fields | Direction and result |
|---|---|---|
| REGISTER | username, password | C → S, REGISTER_OK or ERROR |
| REGISTER_OK | none | S → C, still signed out |
| LOGIN | username, password | C → S, LOGIN_OK or ERROR |
| LOGIN_OK | session_id | S → C, start pending replay |
| LOGOUT | none | C → S, invalidate session and close |
| ERROR | code (integer), detail (text), transfer_id? | Failure of current operation |
| GROUP_JOIN | group_id | C → S, check access, reply GROUP_JOINED |
| GROUP_JOINED | group_id, conversation_id | S → C, membership confirmed |
| HISTORY | conversation_id, before_id? | C → S, fetch older records exclusively before cursor |
| HISTORY_END | conversation_id, more (boolean) | S → C after zero or more history MSG frames |
| MSG | conversation_id, message_id, text | C → S, persist then STORED |
| MSG | conversation_id, message_id, text, sender, source, created_at? | S → C, source is live, offline or history |
| STORED | conversation_id, message_id, created_at? | S → author after database commit |
| DELIVERED | conversation_id, message_id, recipient? (server only) | Recipient → S → author after receipt |
| READ | conversation_id, message_id | Recipient → S → author when private message opens |
| TYPING | conversation_id, active (boolean) | C → S → private peer, no acknowledgement |
| PING | nonce | Either authenticated endpoint requests a liveness check |
| PONG | nonce | Echo the exact PING nonce once, no further reply |

Use the same conversation ID for both participants. Sender generates a
unique message ID once per message. Server derives sender from the session,
rejects conflicting ID reuse and tracks delivery per recipient. Replay
undelivered messages with unchanged IDs after LOGIN_OK. Merge duplicates
by ID and repeat delivery acknowledgement if lost. History never generates
delivery acknowledgements. Allow one history query at a time.

Typing true refreshes a three-second display timer. False clears immediately.
Neither typing nor liveness probes enter history or offline queues. PING/PONG
are TCP diagnostics independent of UDP presence. Call ping_reply only after
authentication. It returns a single PONG for PING and None otherwise.
Use a fresh nonce per probe, match outstanding nonces on the same connection
and ignore unsolicited or expired replies. Use the initiating
clock for round-trip time, not as a one-way event measurement.

Example bodies (prefix omitted)

    {"type":"PING","nonce":"p1"}
    {"type":"PONG","nonce":"p1"}
    {"type":"TYPING","conversation_id":"p:Ali:Mira","active":true}
    {"type":"MSG","conversation_id":"p:Ali:Mira","message_id":"m1","text":"سلام"}
    {"type":"STORED","conversation_id":"p:Ali:Mira","message_id":"m1","created_at":"2026-12-01T12:00:00+00:00"}

## Discovery, presence and files

UDP carries one unprefixed UTF-8 JSON object per datagram. Treat discovery
as a hint only. Never replace the configured TLS trust or name with a hint.

| Type | Other fields | Exchange |
|---|---|---|
| DISCOVER | nonce | Broadcast locally, retry after one second |
| ANNOUNCE | nonce, server_address, tcp_port, udp_port | Server or R1 echoes nonce with address string and integer ports 1–65535 |
| HEARTBEAT | session_id | Client unicast every five seconds |
| ONLINE_LIST | users (array of usernames) | Server snapshot replaces prior list, expire after three misses |

Session ID is a public correlation label. Never authorize operations with
it alone. The server accepts a heartbeat only from the address of that session's
TLS connection, so NAT must not sit between a client and the server. The client
connects its UDP socket to the verified TLS peer and ignores other sources.
Neither check stops someone who can forge packets on the LAN. The worst result
is a wrong contact list, because sign-in, chat and files use TLS.

Relay over the same TLS stream. Each row requires transfer_id plus the
fields below. Sender waits for explicit acceptance before sending chunks.

| Type | Additional fields | Direction |
|---|---|---|
| FILE_START | recipient, name, size (nonnegative integer bytes), sha256 (64 lowercase hex digits) | Sender → receiver via server, server adds sender |
| FILE_ACCEPT | accepted (boolean) | Receiver → sender, false ends offer |
| FILE_DATA | index (zero-based integer), data (standard padded Base64 string) | Sender → receiver in order |
| FILE_END | none | Sender signals completion |
| FILE_OK | none | Receiver confirms verified size and digest |

Names and server_address are limited to 128 UTF-8 bytes. The codec rejects
path separators, colons, control bytes and dot paths in file names. The
receiver must still enforce platform-specific safe storage. Reject unsafe filenames and out-of-order chunks. Limit raw chunks to
24,576 bytes (32,768 Base64 characters). Check the entire serialized frame
including metadata. On failure discard temporary data and report ERROR
with optional transfer_id for transfer errors only.

The server enforces these rules in server/files.py:

- States run offered, active, sent. Only the receiver sends FILE_ACCEPT and
  FILE_OK. Only the sender sends FILE_DATA and FILE_END.
- A wrong state, index or size ends the transfer with ERROR 400 to both users.
- Offers over 100 MiB return 413. An offline recipient returns 400. An offer
  returns 403 if either user is already in a transfer.
- A transfer belongs to two connections, not two names. A disconnect ends it.
- ERROR with a transfer_id cancels that transfer and keeps the connection open.
  Late frames for an ended transfer are ignored. An ID works once.

## Chat integration

Use client.network.Client(config) with a loaded TLS configuration. Call
register if needed, then login before starting a single receive loop.
After login each receive returns one event. Dispatch by type and source
because live events can arrive during a history request. Use send for other
validated TCP events. Discovery may supply an endpoint before connection.
Keep the configured CA and TLS name. UDP never uses this stream.

- private_id(peer) builds `p:first:second` from two distinct, case-sensitive
  usernames sorted in ASCII order. The first valid send creates both
  memberships atomically. Invalid recipients return 400.
- join(group) creates or joins an open group with a case-sensitive name
  of 1–32 ASCII letters, digits or underscores. GROUP_JOINED returns
  `g:name`. Joining again is safe. Membership persists across logout.
  Only members may post or request history (403 otherwise). A late joiner
  sees only messages sent during membership. The server has no invitation message or direct member-add operation. The desktop may send a private invitation using ordinary MSG text; the receiver explicitly calls GROUP_JOIN.
- message(conversation, text) returns a random 128-bit hex ID. Use it to
  correlate STORED and retry identical sends. Changed content under the
  same ID returns 400. The authenticated connection determines the sender.
  Blank text returns 400. The server reserves space for history metadata
  before commit and rejects overflow with 413.
- Server MSG and STORED add created_at (UTC ISO 8601 with +00:00).
  On commit each recipient has an independent pending row. Call delivered(event)
  once a live message has been accepted. The server derives recipient from
  the session and adds it to DELIVERED for the author. Repeated receipts
  are idempotent. These server-only additions are optional when decoding
  earlier frames. Neither STORED nor DELIVERED implies READ.
- history(conversation) requests up to 50 newest visible messages, returned
  oldest first by (created_at, message_id). If HISTORY_END.more is true,
  use the first returned ID as before_id for the next page. The cursor must
  be visible in that conversation. Do not acknowledge history. See the replay rules below.

## Reconnection and receipts

Each SQLite deliveries row belongs to one (message_id, recipient) pair.
A partial index covers pending rows. The transaction creating the message
also records all recipients, including offline group members. STORED means
that transaction committed. No acknowledgement is needed from the sender.

1. After LOGIN_OK the server replays the signed-in user's pending rows in
   insertion order with source offline and the original IDs and timestamps.
   The login worker takes a high-water mark on the append-only messages
   table while holding the outgoing lock. Live routing skips rows up to
   that mark. Later live traffic can interleave with replay.
2. Up to 16 replay messages await acknowledgement at once. For every
   received MSG call Client.accept(event) in the receive loop. It merges
   by account, conversation and message ID before acknowledging live and
   offline copies. Render only new entries. History merges without receipts.
   Reuse the same inbox dictionary when constructing a replacement Client.
3. The server checks the authenticated recipient and conversation. The first
   DELIVERED requires a live or replay frame sent on this session. It sets
   delivered_at once, frees replay capacity and alerts the online author.
   On opening an accepted private message call Client.read(event). READ
   requires delivered_at and sets read_at once. Invalid receipts return
   403. Repeats leave timestamps unchanged and produce no new notification.

Pending messages survive restarts. Delivery attempts repeat on reconnect
until acknowledged. Losing an acknowledgement can repeat a frame. This is
at-least-once replay with deduplicated presentation while the inbox survives.
The in-memory inbox is lost on client process exit. Recover acknowledged
content through history. Receipt notifications to offline authors are not
queued. A receipt records a client assertion, not proof a human read it.

## Transient client state

Client.typing(private_id, active) requires two existing accounts and the
authenticated sender in the canonical private ID. It works before the first
message. No typing state enters SQLite. Poll is_typing(private_id) for display.
True refreshes the three-second monotonic deadline. False clears immediately.
Peer loss expires naturally. Closing the local client clears all indicators.

With a running receiver, call Client.ping() for one outstanding probe.
Only a matching PONG cancels the deadline (default ten seconds). A missed
deadline, including a stalled receiver, closes the connection. The server
releases the session on disconnect or inactivity timeout. Probes are explicit
and independent of UDP presence. Reconnect with a fresh TLS client and login.


## Optional shared profile photos

See [AVATAR_PROTOCOL.md](AVATAR_PROTOCOL.md) for bounded authenticated avatar requests and validation. They use the same TCP/TLS framing and do not change UDP discovery or transport.
