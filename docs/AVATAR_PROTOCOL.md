# Optional profile photos

Profile photos are an application-layer extension carried by the existing authenticated TCP/TLS connection and length-prefixed JSON frames. UDP discovery and presence are unchanged; images are never included in those datagrams.

- `SET_AVATAR {avatar}` (client → server): canonical Base64 PNG; empty string removes the image. No username is accepted in this request: the authenticated session identifies the owner.
- `GET_AVATAR {username}` (client → server): requests the current avatar of a named account. An account with no avatar (or an unknown account) produces empty avatar text.
- `AVATAR {username, avatar}` (server → client): reply to either request. The value may be empty. A client receives replies through its normal receive loop rather than starting a second socket reader.

`Client.set_avatar(png_bytes)` or `Client.set_avatar(None)` and `Client.get_avatar(username)` can be queued by the existing desktop session. The GUI handles `AVATAR` events on its own thread, decodes bytes and caches the received photo by username. Refetch at login, on contact selection or periodic presence refresh to see edits made on another device. There is no unsolicited broadcast or global real-time synchronization.

Images must be normalized RGB/RGBA PNG, 8-bit, non-interlaced, at most 96×96, at most 24 KiB raw. Only IHDR/IDAT/IEND chunks are accepted; image metadata should be stripped by the client. The wire validator checks canonical Base64, size, header, CRC and bounded decompression. The separate SQLite `avatars` table is initialized without replacing or modifying old account rows. Clearing removes the row. Photo writes are owner-only, and retrieval requires authentication; any logged-in account can fetch another authenticated user's public profile image by username. No private photograph should be uploaded without the account holder's knowledge.
