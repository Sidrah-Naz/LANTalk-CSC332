# LANTalk wire contract for review

The shared codec validates structure and direction. Application workflows,
permissions, timers, network configuration and TLS belong to later stages.

Use send_message and receive_message with sender="client" or sender="server"
for the origin of each frame. Set the expected origin from the connection.
For UDP, encode_message and decode_message take transport="udp" and the
same sender argument (use server for R1 announcements). No UDP I/O is included.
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

- Catch ProtocolError at the message boundary and inspect its code. Reject before reading a body.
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
| ERROR | code (integer), detail (text) | Failure of current operation |
| GROUP_JOIN | group_id | C → S, check access, reply GROUP_JOINED |
| GROUP_JOINED | group_id, conversation_id | S → C, membership confirmed |
| HISTORY | conversation_id, before_id? | C → S, fetch older records exclusively before cursor |
| HISTORY_END | conversation_id, more (boolean) | S → C after zero or more history MSG frames |
| MSG | conversation_id, message_id, text | C → S, persist then STORED |
| MSG | conversation_id, message_id, text, sender, source | S → C, source is live, offline or history |
| STORED | conversation_id, message_id | S → author after database commit |
| DELIVERED | conversation_id, message_id | Recipient → S → author after receipt |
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
    {"type":"TYPING","conversation_id":"c1","active":true}
    {"type":"MSG","conversation_id":"c1","message_id":"m1","text":"سلام"}
    {"type":"STORED","conversation_id":"c1","message_id":"m1"}

## Fatimah's integration boundary

UDP carries one unprefixed UTF-8 JSON object per datagram. Treat discovery
as a hint only. Never replace the configured TLS trust or name with a hint.

| Type | Other fields | Exchange |
|---|---|---|
| DISCOVER | nonce | Broadcast locally, retry after one second |
| ANNOUNCE | nonce, server_address, tcp_port, udp_port | Server or R1 echoes nonce with address string and integer ports 1–65535 |
| HEARTBEAT | session_id | Client unicast every five seconds |
| ONLINE_LIST | users (array of usernames) | Server snapshot replaces prior list, expire after three misses |

Session ID is a public correlation label. Never authorize operations with
it alone. Review spoofing protection before implementing presence.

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
