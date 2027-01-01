# Discovery, contacts and files

How Fatimah's part works, in the order to read the code. Message fields are in [protocol.md](protocol.md).

## Try it on one laptop

Follow the README setup, then start the server and two clients with `config/example.json`.

1. Type a wrong server address and click **Find server**. It is corrected.
2. Sign in as two users. Each appears under **ONLINE** in the other window within about five seconds.
3. Click the name, then **Send file**. Accept it in the other window.
4. Open the received file in `downloads/`. Try Decline and Cancel too.

## Discovery

`client/discovery.py` broadcasts DISCOVER with a random nonce. `Responder` in `server/discovery.py` copies the nonce into ANNOUNCE, so the client can match the answer to its own question. If nothing arrives in one second, the client sends again, up to five times.

Broadcasts stop at a router. R1 therefore runs the same Responder for LAN-B and announces the server's address on LAN-A. `discovery_network` keeps R1 from answering LAN-A as well.

The answer is only a hint. A fake server could reply, but it cannot pass the TLS certificate check, so it never receives a password.

## Live contacts

After sign-in, `client/presence.py` sends HEARTBEAT every five seconds. `Server.online` notes the time and returns everyone seen in the last 15 seconds. Each reply is the complete list, so a lost packet is repaired by the next one. After three missed replies the window shows Unavailable instead of old names.

The server accepts a heartbeat only from the address of that user's TLS connection. The session ID is visible on the LAN, and it can never sign anyone in.

## File sharing

1. The sender's thread calculates the size and SHA-256, then sends FILE_START.
2. The receiver clicks Accept, which sends FILE_ACCEPT. No file data moves before this.
3. The sender reads 24 KiB at a time and sends numbered FILE_DATA messages, then FILE_END.
4. The receiver writes to a temporary file, then compares the size and SHA-256.
5. Only a match gets the real file name, and FILE_OK tells the sender. Anything else is deleted.

`server/files.py` checks who may send what in each state. It forwards chunks and stores nothing. `client/transfers.py` gives each file one thread and one inbox. The network receiver and the buttons only put items in the inbox, so the disk never blocks chat or the window.

File names come from another person, so `safe_name` replaces unsafe characters and Windows reserved names. An existing file is never replaced.

## Chat during a transfer

Chat and file chunks share one TLS connection. Three choices keep chat moving:

- **Small chunks.** The send lock is released after each one.
- **FairLock.** A normal lock can be retaken by the busy file loop. FairLock serves threads in the order they asked.
- **128 KiB socket buffers.** Large buffers let megabytes of file data queue ahead of chat.

One simulated check sent 8 MiB through a proxy limited to about 5 Mbit/s. PING took about 4.5 seconds with default buffers and 0.4 seconds with 128 KiB. This was a single run on one Linux computer, not a lab result.

## One TLS connection, two threads

One thread reads the connection while others write to it. Python 3.12 does not protect that, and stress tests with a file and busy chat dropped the connection in 8 of 29 transfers. `shared/safetls.py` lets only one thread at a time into the TLS code and waits for the network outside the lock. The same stress test then had no drops in 30 transfers on Python 3.12 and 22 on Python 3.13. The simulated network measurements in experiments/simulated-network/ were made with this fix.

## Limits

- One transfer per user at a time. This also avoids two users blocking each other with large streams in both directions.
- 100 MiB per file, no resume, and the receiver must be online.
- Base64 makes file data about one third larger on the wire.
- The server decrypts traffic, so it could read a file while relaying it.
- An online list of many long names can exceed one Ethernet packet and be fragmented.

## Questions to prepare

1. **Why UDP for discovery?** The client does not know an address yet, and TCP cannot broadcast.
2. **Why does R1 answer on LAN-B?** Routers do not forward local broadcasts.
3. **What if ANNOUNCE is lost?** The client asks again after one second.
4. **Why hash when TCP has checksums?** SHA-256 checks the whole path, including the relay and both disks.
5. **Why 24 KiB chunks?** They become 32 KiB in Base64, fit in the 64 KiB frame and let chat in often.
6. **What if the sender disconnects?** The server tells the receiver, which deletes the partial file.
