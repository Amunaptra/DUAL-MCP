"""DUAL named sessions: a metadata-only SQLite store of native session ids.

    with sessions.slot(host, peer, project, task) as s:
        ... run the peer, resuming s.sid when it is not None ...
        s.save(new_sid)          # only after a successful consultation

One row per exact (host, peer, project, task). No prompt or answer text is ever stored.
A lease row blocks a second consultation on the same key, across processes, and is
taken over after STALE seconds. Every database transaction is short and closed before
the model runs. File: %LOCALAPPDATA%/DUAL-MCP/sessions.sqlite3
"""
import contextlib
import os
import sqlite3
import time
import uuid

STALE = 420  # seconds after which an unreleased lease may be taken over
RECENT = 20
ERRORS = (sqlite3.Error, OSError, UnicodeError)
KEY = "host=? AND peer=? AND project=? AND task=?"
SCHEMA = """CREATE TABLE IF NOT EXISTS sessions (
    host TEXT NOT NULL, peer TEXT NOT NULL, project TEXT NOT NULL, task TEXT NOT NULL,
    sid TEXT, updated REAL, lease TEXT, leased REAL,
    PRIMARY KEY (host, peer, project, task))"""


class SessionError(Exception):
    """The store cannot be used; the caller may continue without a session."""


class Busy(SessionError):
    """Another consultation holds this exact key right now."""


def _path():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(base, "DUAL-MCP", "sessions.sqlite3")


@contextlib.contextmanager
def _db():
    """One short write transaction on a fresh connection, always closed on exit."""
    path = _path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        con.execute("BEGIN IMMEDIATE")  # serialises processes; waits up to 10 s for the file lock
        con.execute(SCHEMA)
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def _uuid(value):
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None


class slot:
    """Context manager holding the lease for one (host, peer, project, task) key."""

    def __init__(self, host, peer, project, task):
        self.key = (host, peer, project, task)
        if not all(isinstance(part, str) for part in self.key):
            raise TypeError("host, peer, project ve task str olmalı")
        self.sid, self._token = None, None

    def __enter__(self):
        token, now = uuid.uuid4().hex, time.time()
        try:
            with _db() as con:
                row = con.execute(f"SELECT sid, lease, leased FROM sessions WHERE {KEY}", self.key).fetchone()
                # abs(): a lease stamped far in the future (clock change) is stale too
                if row and row[1] and abs(now - (row[2] or 0)) < STALE:
                    raise Busy("bu oturum için başka bir danışma sürüyor")
                con.execute(
                    "INSERT INTO sessions (host, peer, project, task, lease, leased) VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT (host, peer, project, task) DO UPDATE SET lease=excluded.lease, leased=excluded.leased",
                    self.key + (token, now))
        except ERRORS as exc:
            raise SessionError(f"oturum deposu kullanılamıyor ({type(exc).__name__})") from None
        self.sid, self._token = (_uuid(row[0]) if row else None), token
        return self

    def save(self, sid):
        """Record the native session id. False if the lease was lost or the store failed."""
        clean = _uuid(sid) if isinstance(sid, str) else None
        if clean is None:
            raise ValueError("sid bir UUID dizgisi olmalı")
        try:
            with _db() as con:
                saved = con.execute(f"UPDATE sessions SET sid=?, updated=? WHERE {KEY} AND lease=?",
                                    (clean, time.time()) + self.key + (self._token,)).rowcount == 1
        except ERRORS:
            return False
        if saved:
            self.sid = clean
        return saved

    def __exit__(self, *exc_info):
        try:
            with _db() as con:
                con.execute(f"UPDATE sessions SET lease=NULL, leased=NULL WHERE {KEY} AND lease=?",
                            self.key + (self._token,))
                con.execute(f"DELETE FROM sessions WHERE {KEY} AND sid IS NULL AND lease IS NULL", self.key)
        except ERRORS:
            pass  # the lease simply goes stale after STALE seconds
        self._token = None
        return False


def recent(host, project, limit=RECENT):
    """Newest saved sessions for a host and project: [{"peer", "task", "sid", "updated"}, ...]."""
    if not os.path.isfile(_path()):
        return []
    try:
        with _db() as con:
            rows = con.execute(
                "SELECT peer, task, sid, updated FROM sessions WHERE host=? AND project=? AND sid IS NOT NULL "
                "ORDER BY updated DESC, rowid DESC LIMIT ?", (host, project, limit)).fetchall()
    except ERRORS as exc:
        raise SessionError(f"oturum deposu kullanılamıyor ({type(exc).__name__})") from None
    return [dict(zip(("peer", "task", "sid", "updated"), row)) for row in rows]
