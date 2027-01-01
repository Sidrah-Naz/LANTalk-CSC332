"""One SQLite handle per worker. Hash before taking a database write lock."""
import hashlib
import hmac
import re
import secrets
import sqlite3
from contextlib import closing

ITERATIONS = 600_000


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript("""
            BEGIN;
            CREATE TABLE IF NOT EXISTS accounts (
                username TEXT PRIMARY KEY NOT NULL,
                salt BLOB NOT NULL CHECK(length(salt) = 16),
                iterations INTEGER NOT NULL CHECK(iterations > 0),
                digest BLOB NOT NULL CHECK(length(digest) = 32)
            );
            CREATE TABLE IF NOT EXISTS avatars (
                username TEXT PRIMARY KEY REFERENCES accounts(username),
                image BLOB NOT NULL CHECK(length(image) BETWEEN 1 AND 24576)
            );
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('private', 'group'))
            );
            CREATE TABLE IF NOT EXISTS members (
                conversation_id TEXT REFERENCES conversations(id) NOT NULL,
                username TEXT REFERENCES accounts(username) NOT NULL,
                PRIMARY KEY(conversation_id, username)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY NOT NULL,
                conversation_id TEXT NOT NULL,
                sender TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(conversation_id, sender)
                    REFERENCES members(conversation_id, username)
            );
            CREATE TABLE IF NOT EXISTS deliveries (
                message_id TEXT REFERENCES messages(id) NOT NULL,
                recipient TEXT REFERENCES accounts(username) NOT NULL,
                delivered_at TEXT,
                read_at TEXT,
                PRIMARY KEY(message_id, recipient)
            );
            CREATE INDEX IF NOT EXISTS history_order
                ON messages(conversation_id, created_at, id);
            CREATE INDEX IF NOT EXISTS pending_by_user
                ON deliveries(recipient, message_id) WHERE delivered_at IS NULL;
            COMMIT;
        """)


def valid_credentials(username, password):
    return (bool(re.fullmatch(r"[A-Za-z0-9_]{3,32}", username))
            and 12 <= len(password) <= 128 and bool(password.strip()))


def derive(password, salt, rounds):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)


def register(db, username, password):
    salt = secrets.token_bytes(16)
    digest = derive(password, salt, ITERATIONS)
    with db:
        result = db.execute(
            "INSERT INTO accounts(username,salt,iterations,digest) VALUES(?,?,?,?) "
            "ON CONFLICT(username) DO NOTHING",
            (username, salt, ITERATIONS, digest))
    return result.rowcount == 1


def authenticate(db, username, password):
    row = db.execute("SELECT salt,iterations,digest FROM accounts WHERE username=?",
                     (username,)).fetchone()
    # Unknown usernames still incur a full derivation.
    salt, rounds, expected = row or (bytes(16), ITERATIONS, bytes(32))
    return hmac.compare_digest(derive(password, salt, rounds), expected) and row is not None


def set_avatar(db, username, image):
    """The caller supplies only the authenticated account identity."""
    with db:
        if image:
            db.execute("INSERT INTO avatars(username,image) VALUES(?,?) "
                       "ON CONFLICT(username) DO UPDATE SET image=excluded.image",
                       (username, image))
        else:
            db.execute("DELETE FROM avatars WHERE username=?", (username,))


def get_avatar(db, username):
    row = db.execute("SELECT image FROM avatars WHERE username=?", (username,)).fetchone()
    return row[0] if row else b""
