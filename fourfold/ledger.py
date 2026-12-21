"""Append-only SQLite records with a verified sequence and a durable head."""
from contextlib import contextmanager
import datetime as dt
import fcntl
import hashlib
import json
import sqlite3


class LedgerError(RuntimeError):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
                      default=lambda x: x.isoformat() if isinstance(x, dt.date) else x.item())


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def stable(value):
    """Stable numeric precision for replay despite back-adjustment rescaling."""
    if isinstance(value, dict):
        return {k: stable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [stable(v) for v in value]
    if isinstance(value, float):
        return round(value, 8) or 0.0
    return value


@contextmanager
def exclusive(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "monthly.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


class Ledger:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY, kind TEXT NOT NULL, id TEXT NOT NULL,
                data TEXT NOT NULL, hash TEXT NOT NULL, UNIQUE(kind, id)
            );
            CREATE TRIGGER IF NOT EXISTS no_event_update BEFORE UPDATE ON events
                BEGIN SELECT RAISE(ABORT, 'append-only ledger'); END;
            CREATE TRIGGER IF NOT EXISTS no_event_delete BEFORE DELETE ON events
                BEGIN SELECT RAISE(ABORT, 'append-only ledger'); END;
            CREATE TABLE IF NOT EXISTS head (
                singleton INTEGER PRIMARY KEY CHECK (singleton=1), seq INTEGER, hash TEXT
            );
            INSERT OR IGNORE INTO head VALUES (1, 0, '');
        """)
        self.entries = {}
        self.seq, self.head = 0, ""
        for seq, kind, key, data, checksum in self.db.execute("SELECT * FROM events ORDER BY seq"):
            if seq != self.seq + 1 or digest([self.head, seq, kind, key, data]) != checksum:
                raise LedgerError(f"Ledger integrity failure at record {seq} ({kind} {key})")
            self.entries[kind, key] = json.loads(data)
            self.seq, self.head = seq, checksum
        if self.db.execute("SELECT seq, hash FROM head").fetchone() != (self.seq, self.head):
            raise LedgerError("Ledger integrity failure: recorded head differs from the event chain")

    def append(self, kind, key, value):
        if (kind, key) in self.entries:
            raise LedgerError(f"Already recorded: {kind} {key}")
        data = canonical(stable(value))
        seq = self.seq + 1
        checksum = digest([self.head, seq, kind, key, data])
        with self.db:
            self.db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?)", (seq, kind, key, data, checksum))
            self.db.execute("UPDATE head SET seq=?, hash=? WHERE singleton=1", (seq, checksum))
        self.seq, self.head = seq, checksum
        self.entries[kind, key] = json.loads(data)
        return self.entries[kind, key]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()
