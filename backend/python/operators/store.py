"""Operator state and run history: storage/state/operators.db (SQLite). Never raises into a caller that is mid-run."""
from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DB_PATH = ROOT / "storage" / "state" / "operators.db"
KEEP_RUNS = 50
_lock = threading.Lock()
SCHEMA = """
CREATE TABLE IF NOT EXISTS ops (id TEXT PRIMARY KEY, paused INTEGER DEFAULT 0, failures INTEGER DEFAULT 0, paused_reason TEXT, last_start REAL, state TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, op TEXT NOT NULL, started REAL, ms INTEGER, ok INTEGER, error TEXT, output TEXT);
CREATE INDEX IF NOT EXISTS runs_op ON runs(op, id);
"""


@contextlib.contextmanager
def _db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=5)
    c.row_factory = sqlite3.Row
    try:
        c.executescript(SCHEMA)
        yield c
        c.commit()
    finally:
        c.close()


def get(op: str) -> dict:
    with _lock, _db() as c:
        c.execute("INSERT OR IGNORE INTO ops(id) VALUES(?)", (op,))
        r = dict(c.execute("SELECT * FROM ops WHERE id=?", (op,)).fetchone())
    try:
        r["state"] = json.loads(r["state"] or "{}")
    except ValueError:
        r["state"] = {}                     # corrupt state: start fresh, keep history
    return r


def set_state(op: str, state: dict) -> None:
    with _lock, _db() as c:
        c.execute("INSERT OR IGNORE INTO ops(id) VALUES(?)", (op,))
        c.execute("UPDATE ops SET state=? WHERE id=?", (json.dumps(state), op))


def touch_start(op: str) -> None:
    with _lock, _db() as c:
        c.execute("INSERT OR IGNORE INTO ops(id) VALUES(?)", (op,))
        c.execute("UPDATE ops SET last_start=? WHERE id=?", (time.time(), op))


def record_run(op: str, started: float, ms: int, ok: bool, error: str, output: str) -> None:
    with _lock, _db() as c:
        c.execute("INSERT INTO runs(op, started, ms, ok, error, output) VALUES(?,?,?,?,?,?)", (op, started, ms, int(ok), error[:300], output[:600]))
        c.execute("DELETE FROM runs WHERE op=? AND id NOT IN (SELECT id FROM runs WHERE op=? ORDER BY id DESC LIMIT ?)", (op, op, KEEP_RUNS))


def set_failures(op: str, n: int) -> None:
    with _lock, _db() as c:
        c.execute("INSERT OR IGNORE INTO ops(id) VALUES(?)", (op,))
        c.execute("UPDATE ops SET failures=? WHERE id=?", (n, op))


def set_paused(op: str, paused: bool, reason: str = "") -> None:
    with _lock, _db() as c:
        c.execute("INSERT OR IGNORE INTO ops(id) VALUES(?)", (op,))
        c.execute("UPDATE ops SET paused=?, paused_reason=?, failures=CASE WHEN ?=0 THEN 0 ELSE failures END WHERE id=?", (int(paused), reason[:200], int(paused), op))


def last_runs(op: str, limit: int = 5) -> list[dict]:
    with _lock, _db() as c:
        return [dict(r) for r in c.execute("SELECT started, ms, ok, error, substr(output,1,200) AS output FROM runs WHERE op=? ORDER BY id DESC LIMIT ?", (op, limit))]
