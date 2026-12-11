"""Phone digest store: the briefing text Jasper prepared, kept on this PC so the phone can read and speak it.

Small SQLite file (storage/state/digests.db): the last 30 days of digests plus the digest language. The schedule itself stays in the
existing briefing_config (core/services/briefing_service.py). See docs/openjarvis-adoption/C3-phone-digest.md.
"""
from __future__ import annotations

import contextlib
import logging
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("jasper.digest")
ROOT = Path(__file__).resolve().parents[4]
DB_PATH = ROOT / "storage" / "state" / "digests.db"
KEEP_DAYS = 30
LANGUAGES = ("english", "hinglish", "hindi")
_lock = threading.Lock()
SCHEMA = """
CREATE TABLE IF NOT EXISTS digests (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, created_at TEXT NOT NULL,
  language TEXT NOT NULL, text TEXT NOT NULL, read_at TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


@contextlib.contextmanager
def _db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_language() -> str:
    try:
        with _lock, _db() as c:
            row = c.execute("SELECT value FROM settings WHERE key='language'").fetchone()
        return row["value"] if row and row["value"] in LANGUAGES else "english"
    except Exception:  # noqa: BLE001 - reading a preference must never break a briefing
        return "english"


def set_language(language: str) -> str:
    if language not in LANGUAGES:
        raise ValueError("unknown language")
    with _lock, _db() as c:
        c.execute("INSERT INTO settings(key,value) VALUES('language',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (language,))
    return language


def add(kind: str, text: str, language: str) -> int:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
    with _lock, _db() as c:
        c.execute("DELETE FROM digests WHERE created_at < ?", (cutoff,))
        cur = c.execute("INSERT INTO digests(kind, created_at, language, text) VALUES(?,?,?,?)", (kind, _now(), language, text))
        return int(cur.lastrowid)


def latest() -> dict | None:
    with _lock, _db() as c:
        row = c.execute("SELECT * FROM digests ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def history(limit: int = 10) -> list[dict]:
    with _lock, _db() as c:
        rows = c.execute("SELECT id, kind, created_at, read_at, substr(text,1,140) AS preview FROM digests ORDER BY id DESC LIMIT ?", (max(1, min(limit, 50)),)).fetchall()
    return [dict(r) for r in rows]


def mark_read(digest_id: int) -> bool:
    with _lock, _db() as c:
        cur = c.execute("UPDATE digests SET read_at=? WHERE id=? AND read_at IS NULL", (_now(), digest_id))
        return cur.rowcount > 0


def wipe() -> int:
    with _lock, _db() as c:
        return c.execute("DELETE FROM digests").rowcount
