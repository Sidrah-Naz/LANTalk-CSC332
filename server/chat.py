"""Transactional chat operations. Return only committed data to the router."""
from datetime import datetime, timezone
import re

from shared.protocol import ProtocolError, encode_message

PAGE = 50


def join(db, user, group):
    if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", group):
        raise ProtocolError("Invalid group")
    cid = "g:" + group
    with db:
        db.execute("INSERT OR IGNORE INTO conversations VALUES (?, 'group')", (cid,))
        db.execute("INSERT OR IGNORE INTO members VALUES (?, ?)", (cid, user))
    return dict(type="GROUP_JOINED", group_id=group, conversation_id=cid)


def require_member(db, cid, user):
    if not db.execute("SELECT 1 FROM members WHERE conversation_id=? AND username=?",
                      (cid, user)).fetchone():
        raise ProtocolError("Membership required", 403)


def private_names(db, cid, user):
    names = cid.split(":")[1:]
    if not cid.startswith("p:") or len(names) != 2 or user not in names or names[0] >= names[1]:
        raise ProtocolError("Invalid private conversation")
    if db.execute("SELECT count(*) FROM accounts WHERE username IN (?,?)", names).fetchone()[0] != 2:
        raise ProtocolError("Unknown recipient")
    return names


def prepare_private(db, cid, user):
    names = private_names(db, cid, user)
    db.execute("INSERT OR IGNORE INTO conversations VALUES (?, 'private')", (cid,))
    db.executemany("INSERT OR IGNORE INTO members VALUES (?, ?)", [(cid, n) for n in names])


def store(db, user, msg):
    cid, mid = msg["conversation_id"], msg["message_id"]
    if not msg["text"].strip():
        raise ProtocolError("Empty message")
    with db:
        # Serialize check-and-insert, including the membership snapshot.
        db.execute("BEGIN IMMEDIATE")
        if cid.startswith("p:"):
            prepare_private(db, cid, user)
        require_member(db, cid, user)
        old = db.execute("SELECT conversation_id,sender,body,created_at FROM messages WHERE id=?",
                         (mid,)).fetchone()
        if old and old[:3] != (cid, user, msg["text"]):
            raise ProtocolError("Conflicting message ID")
        stamp = old[3] if old else datetime.now(timezone.utc).isoformat()
        ack = dict(type="STORED", conversation_id=cid, message_id=mid, created_at=stamp)
        if old:
            return ack, None, [], None
        event = dict(msg, sender=user, source="live", created_at=stamp)
        # Reserve space for longer source labels before accepting the message.
        encode_message(dict(event, source="history"), sender="server")
        inserted = db.execute("INSERT INTO messages(id,conversation_id,sender,body,created_at) VALUES(?,?,?,?,?)",
                   (mid, cid, user, msg["text"], stamp))
        peers = [row[0] for row in db.execute(
            "SELECT username FROM members WHERE conversation_id=? AND username<>?", (cid, user))]
        db.executemany("INSERT INTO deliveries(message_id,recipient) VALUES(?,?)",
                       [(mid, peer) for peer in peers])
    return ack, event, peers, inserted.lastrowid


def pending(db, user, after, cutoff, limit):
    return db.execute("""
        SELECT m.rowid, m.id, m.conversation_id, m.sender, m.body, m.created_at
        FROM deliveries d JOIN messages m ON m.id=d.message_id
        WHERE d.recipient=? AND d.delivered_at IS NULL
          AND m.rowid > ? AND m.rowid <= ?
        ORDER BY m.rowid LIMIT ?
    """, (user, after, cutoff, limit)).fetchall()


def receipt(db, user, msg, offered):
    mid, cid = msg["message_id"], msg["conversation_id"]
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""
            SELECT sender, delivered_at, read_at FROM messages
            JOIN deliveries ON messages.id=deliveries.message_id
            WHERE id=? AND conversation_id=? AND recipient=?
        """, (mid, cid, user)).fetchone()
        if not row:
            raise ProtocolError("Invalid receipt", 403)
        author, delivered, read = row
        if msg["type"] == "READ":
            if not delivered or not cid.startswith("p:"):
                raise ProtocolError("Private delivery required", 403)
            if read:
                return None
            db.execute("UPDATE deliveries SET read_at=CURRENT_TIMESTAMP "
                       "WHERE message_id=? AND recipient=?", (mid, user))
        else:
            if delivered:
                return None
            if not offered:
                raise ProtocolError("Message not sent on this session", 403)
            db.execute("UPDATE deliveries SET delivered_at=CURRENT_TIMESTAMP "
                       "WHERE message_id=? AND recipient=?", (mid, user))
    return author


def history(db, user, msg):
    cid = msg["conversation_id"]
    # A valid pair can open an empty chat before its first stored message.
    if cid.startswith("p:") and not db.execute(
            "SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
        private_names(db, cid, user)
        if "before_id" in msg:
            raise ProtocolError("Invalid history cursor")
        yield dict(type="HISTORY_END", conversation_id=cid, more=False)
        return
    require_member(db, cid, user)
    # Joining a public group never grants access to pre-join messages.
    visible = """ FROM messages m WHERE conversation_id=? AND
        (sender=? OR EXISTS (SELECT 1 FROM deliveries d
         WHERE d.message_id=m.id AND d.recipient=?))"""
    params = [cid, user, user]
    if "before_id" in msg:
        cursor = db.execute("SELECT created_at,id" + visible + " AND id=?",
                            params + [msg["before_id"]]).fetchone()
        if not cursor:
            raise ProtocolError("Invalid history cursor")
        visible += " AND (created_at,id) < (?,?)"
        params.extend(cursor)
    rows = db.execute("SELECT id,sender,body,created_at" + visible +
                      " ORDER BY created_at DESC,id DESC LIMIT ?", params + [PAGE + 1]).fetchall()
    for mid, sender, text, stamp in reversed(rows[:PAGE]):
        yield dict(type="MSG", source="history", sender=sender, text=text,
                   conversation_id=cid, message_id=mid, created_at=stamp)
    yield dict(type="HISTORY_END", conversation_id=cid, more=len(rows) > PAGE)
