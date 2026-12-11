"""Per-turn traces: what each chat turn actually did (route, tools, model, timings), so speed and quality questions get numbers.

Idea from OpenJarvis `traces/` (TraceStore, TraceCollector, TraceAnalyzer, Apache-2.0); this implementation is ours and much smaller.
Privacy (decision D7): NO message text is ever stored, only lengths, names and timings. Writing is fire-and-forget and never raises.
See docs/openjarvis-adoption/B3-traces.md.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import json
import logging
import os
import sqlite3
import statistics
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("jasper.traces")
ROOT = Path(__file__).resolve().parents[3]
DB_PATH = ROOT / "storage" / "state" / "traces.db"
RETENTION_DAYS = 90
ROUTES = ("fast", "plain", "plain_fallback", "tool", "error")

SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, channel TEXT, slug TEXT, route TEXT, lang TEXT, model TEXT, tier TEXT,
  tokens_in INTEGER, tokens_out INTEGER, first_event_s REAL, first_text_s REAL, total_s REAL,
  tools TEXT, tool_errors INTEGER DEFAULT 0, loop_blocked INTEGER DEFAULT 0, memory_used INTEGER DEFAULT 0,
  user_chars INTEGER, reply_chars INTEGER, error TEXT
);
CREATE INDEX IF NOT EXISTS turns_ts ON turns(ts);
"""
COLUMNS = ["ts", "channel", "slug", "route", "lang", "model", "tier", "tokens_in", "tokens_out", "first_event_s", "first_text_s", "total_s",
           "tools", "tool_errors", "loop_blocked", "memory_used", "user_chars", "reply_chars", "error"]

_lock = threading.Lock()
_stats = {"written": 0, "failed": 0}
_last_purge = 0.0


def enabled() -> bool:
    return os.getenv("TRACES_ENABLED", "1").strip().lower() not in ("0", "false", "off", "no")


@dataclass
class TurnTrace:
    """Facts about one turn, filled in as it runs. No text is kept: only lengths."""
    channel: str = "app"
    slug: str = ""
    lang: str = ""
    user_chars: int = 0
    t0: float = field(default_factory=time.monotonic)
    route: str = "tool"
    model: str = ""
    tier: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    first_event_s: float | None = None
    first_text_s: float | None = None
    tools: list[str] = field(default_factory=list)
    tool_errors: int = 0
    loop_blocked: int = 0
    memory_used: bool = False
    reply_chars: int = 0
    error: str = ""
    plain_tried: bool = False

    def mark_event(self) -> None:
        if self.first_event_s is None:
            self.first_event_s = round(time.monotonic() - self.t0, 3)

    def mark_text(self, n: int) -> None:
        self.reply_chars += n
        if self.first_text_s is None and n:
            self.first_text_s = round(time.monotonic() - self.t0, 3)

    def row(self) -> dict:
        return {"ts": time.time(), "channel": self.channel, "slug": self.slug, "route": self.route, "lang": self.lang, "model": self.model, "tier": self.tier,
                "tokens_in": self.tokens_in, "tokens_out": self.tokens_out, "first_event_s": self.first_event_s, "first_text_s": self.first_text_s,
                "total_s": round(time.monotonic() - self.t0, 3), "tools": json.dumps(self.tools[:20]), "tool_errors": self.tool_errors,
                "loop_blocked": self.loop_blocked, "memory_used": int(self.memory_used), "user_chars": self.user_chars, "reply_chars": self.reply_chars,
                "error": self.error[:40]}


_holder: contextvars.ContextVar[TurnTrace | None] = contextvars.ContextVar("turn_trace", default=None)


def begin(**kw) -> tuple[TurnTrace | None, contextvars.Token]:
    t = TurnTrace(**kw) if enabled() else None
    return t, _holder.set(t)


def end(token: contextvars.Token) -> None:
    _holder.reset(token)


def current() -> TurnTrace | None:
    return _holder.get()


def note(**kw) -> None:
    """Add facts to the current turn from anywhere in the call chain. No turn running (background task) -> nothing happens."""
    t = _holder.get()
    if t is None:
        return
    for k, v in kw.items():
        if hasattr(t, k):
            setattr(t, k, v)


def observe_line(t: TurnTrace | None, line: str) -> None:
    """Update the trace from one NDJSON event of the chat stream (cheap: only the event types we need are parsed)."""
    if t is None:
        return
    t.mark_event()
    try:
        ev = json.loads(line)
    except ValueError:
        return
    kind = ev.get("t")
    if kind == "delta":
        t.mark_text(len(ev.get("text", "")))
    elif kind == "tool" and ev.get("status") != "running":
        if ev.get("name"):
            t.tools.append(str(ev["name"])[:40])
        if ev.get("status") == "error":
            t.tool_errors += 1
    elif kind == "done":
        u = ev.get("usage") or {}
        t.model = str(u.get("model") or t.model)[:60]
        t.tokens_in, t.tokens_out = int(u.get("input_tokens") or u.get("prompt_tokens") or 0), int(u.get("output_tokens") or u.get("completion_tokens") or 0)
        if u.get("provider") == "fast":
            t.route = "fast"
    elif kind == "error":
        t.route, t.error = "error", str(ev.get("message", "error"))[:40]


# ---------------------------------------------------------------- storage

def _connect(path: Path | None = None) -> sqlite3.Connection:
    p = path or DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(p), timeout=5)
    c.executescript(SCHEMA)
    return c


@contextlib.contextmanager
def _db(path: Path | None = None):
    c = _connect(path)
    try:
        with c:
            yield c
    finally:
        c.close()


def write_row(row: dict, path: Path | None = None) -> bool:
    try:
        with _lock, _db(path) as c:
            c.execute(f"INSERT INTO turns ({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})", [row.get(k) for k in COLUMNS])
        _stats["written"] += 1
        _maybe_purge(path)
        return True
    except Exception as e:  # noqa: BLE001 - never raise
        _stats["failed"] += 1
        log.warning("trace write failed: %s", e)
        return False


def _maybe_purge(path: Path | None) -> None:
    """At most once a day (per process), drop turns older than the retention window."""
    global _last_purge
    if time.time() - _last_purge > 86400:
        _last_purge = time.time()
        purge(RETENTION_DAYS, path)


def fire(t: TurnTrace | None) -> None:
    """Record the turn without making the reply wait: the write runs on a thread in a background task."""
    if t is None:
        return
    row = t.row()
    try:
        asyncio.get_running_loop().create_task(asyncio.to_thread(write_row, row))
    except RuntimeError:  # no running loop (shutdown): drop it
        pass


def purge(days: int = RETENTION_DAYS, path: Path | None = None) -> int:
    try:
        with _lock, _db(path) as c:
            return c.execute("DELETE FROM turns WHERE ts < ?", (time.time() - days * 86400,)).rowcount
    except Exception as e:  # noqa: BLE001
        log.warning("trace purge failed: %s", e)
        return 0


def wipe(path: Path | None = None) -> None:
    try:
        with _lock, _db(path) as c:
            c.execute("DELETE FROM turns")
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- analyser

def _pct(vals: list[float], p: float):
    if not vals:
        return None
    v = sorted(vals)
    return round(v[min(len(v) - 1, max(0, int(round(p * (len(v) - 1)))))], 2)


def _rows(since: float, until: float | None, path: Path | None) -> list[sqlite3.Row]:
    try:
        with _db(path) as c:
            c.row_factory = sqlite3.Row
            q, args = "SELECT * FROM turns WHERE ts >= ?", [since]
            if until is not None:
                q, args = q + " AND ts < ?", args + [until]
            return c.execute(q + " ORDER BY id", args).fetchall()
    except Exception as e:  # noqa: BLE001
        log.warning("trace read failed: %s", e)
        return []


def summarize(rows) -> dict:
    n = len(rows)
    out: dict = {"turns": n}
    if not n:
        return out
    by_route, by_lang, tool_use, tool_err_turns, errors = {}, {}, {}, {}, {}
    for r in rows:
        by_route[r["route"]] = by_route.get(r["route"], 0) + 1
        by_lang[r["lang"] or "unknown"] = by_lang.get(r["lang"] or "unknown", 0) + 1
        for tname in json.loads(r["tools"] or "[]"):
            tool_use[tname] = tool_use.get(tname, 0) + 1
        if r["tool_errors"]:
            for tname in set(json.loads(r["tools"] or "[]")):
                tool_err_turns[tname] = tool_err_turns.get(tname, 0) + 1
        if r["error"]:
            errors[r["error"]] = errors.get(r["error"], 0) + 1
    ft = [r["first_text_s"] for r in rows if r["first_text_s"] is not None]
    tt = [r["total_s"] for r in rows if r["total_s"] is not None]
    plain_tried = by_route.get("plain", 0) + by_route.get("plain_fallback", 0)
    per_route = {}
    for route in by_route:
        v = [r["first_text_s"] for r in rows if r["route"] == route and r["first_text_s"] is not None]
        per_route[route] = {"turns": by_route[route], "first_text_p50_s": _pct(v, 0.5), "first_text_p95_s": _pct(v, 0.95)}
    per_lang = {}
    for lang in by_lang:
        v = [r["first_text_s"] for r in rows if (r["lang"] or "unknown") == lang and r["first_text_s"] is not None]
        per_lang[lang] = {"turns": by_lang[lang], "first_text_p50_s": _pct(v, 0.5)}
    out.update({
        "by_route": per_route, "by_language": per_lang,
        "first_text_p50_s": _pct(ft, 0.5), "first_text_p95_s": _pct(ft, 0.95), "total_p50_s": _pct(tt, 0.5), "total_p95_s": _pct(tt, 0.95),
        "mean_total_s": round(statistics.mean(tt), 2) if tt else None,
        "plain_fallback_rate": round(by_route.get("plain_fallback", 0) / plain_tried, 3) if plain_tried else None,
        "error_rate": round(by_route.get("error", 0) / n, 3),
        "loop_blocks": sum(r["loop_blocked"] for r in rows),
        "tools_by_use": sorted(({"tool": k, "uses": v, "turns_with_error": tool_err_turns.get(k, 0)} for k, v in tool_use.items()), key=lambda x: -x["uses"])[:10],
        "top_errors": sorted(({"code": k, "n": v} for k, v in errors.items()), key=lambda x: -x["n"])[:5],
        "tokens_in": sum(r["tokens_in"] or 0 for r in rows), "tokens_out": sum(r["tokens_out"] or 0 for r in rows),
    })
    return out


def summary(days: float = 7, path: Path | None = None) -> dict:
    now = time.time()
    return {"days": days, **summarize(_rows(now - days * 86400, None, path)), "writer": dict(_stats)}


def compare(split_ts: float, days_before: float = 7, days_after: float = 7, path: Path | None = None) -> dict:
    """Before/after a change made at split_ts: the same numbers for both windows and the differences that matter."""
    a = summarize(_rows(split_ts - days_before * 86400, split_ts, path))
    b = summarize(_rows(split_ts, split_ts + days_after * 86400, path))
    diff = {}
    for k in ("first_text_p50_s", "first_text_p95_s", "total_p95_s", "error_rate", "plain_fallback_rate"):
        if a.get(k) is not None and b.get(k) is not None:
            diff[k] = round(b[k] - a[k], 3)
    return {"before": a, "after": b, "diff": diff}
