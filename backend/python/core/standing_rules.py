"""Standing rules: narrow, short-lived, revocable permissions for the few Tier-3 actions the founder repeats ("email Kunal").

Idea from OpenJarvis tools/approval_store.py (fingerprinted remembered decisions); the safety model is ours and much stricter:
  * only two action kinds are eligible, each to ONE exact address; a hard denylist is checked in code
  * created only from a phone approval (the biometric-confirmed Tier-3 approval), expires in 30 days (90 max), capped per day
  * never applies to a turn that touched untrusted content (email bodies, web pages, attachments)
  * every use is audited and shown on the phone; revoking is immediate
  * if the store is unreadable the answer is "no rule", i.e. the normal approval
See docs/openjarvis-adoption/B2-standing-rules.md.
"""
from __future__ import annotations

import contextlib
import logging
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("jasper.standing_rules")
ROOT = Path(__file__).resolve().parents[3]
DB_PATH = ROOT / "storage" / "state" / "standing_rules.db"

ELIGIBLE = ("email.send_external", "file.share")      # the whole allowlist
DENY = frozenset({"payment.authorize", "filing.submit", "deploy.production", "secrets.export", "git.merge_main", "linkedin.apply", "mcp.admin",
                  "file.delete", "file.trash", "email.bulk", "email.delete", "drive.trash", "bulk"})
# gate() actions that must always reach a human, whatever facts a caller passes
NEVER = frozenset({"payment.authorize", "filing.submit", "deploy.production", "secrets.export", "git.merge_main", "linkedin.apply",
                   "computer.control", "computer.action"})
DEFAULT_DAYS, MAX_DAYS = 30, 90
DEFAULT_CAP, MAX_CAP = 5, 20
MAX_CREATED_PER_DAY = 5
_ADDR = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, address TEXT NOT NULL, description TEXT, created_at REAL, expires_at REAL,
  daily_cap INTEGER, uses_total INTEGER DEFAULT 0, uses_day TEXT, uses_today INTEGER DEFAULT 0, last_used REAL, revoked INTEGER DEFAULT 0, created_by TEXT);
"""


@dataclass
class Rule:
    id: int
    action: str
    address: str
    description: str
    created_at: float
    expires_at: float
    daily_cap: int
    uses_total: int
    uses_today: int
    last_used: float | None
    revoked: bool

    def public(self) -> dict:
        return {"id": self.id, "action": self.action, "address": self.address, "description": self.description, "expires_at": self.expires_at,
                "daily_cap": self.daily_cap, "uses_total": self.uses_total, "uses_today": self.uses_today, "last_used": self.last_used, "active": self.active()}

    def active(self, now: float | None = None) -> bool:
        return not self.revoked and (now or time.time()) < self.expires_at


@contextlib.contextmanager
def _db(path: Path | None = None):
    p = Path(path) if path else DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(p), timeout=5)
    c.row_factory = sqlite3.Row
    try:
        c.executescript(SCHEMA)
        with c:
            yield c
    finally:
        c.close()


def normalize(address: str) -> str | None:
    """One exact address, lower-cased; anything else (list, wildcard, domain, display-name form with several people) -> None."""
    a = (address or "").strip().lower()
    m = re.fullmatch(r".*<([^<>]+)>", a)
    if m:
        a = m.group(1).strip()
    return a if _ADDR.match(a) and "*" not in a and "," not in a and ";" not in a else None


def is_eligible(action: str) -> bool:
    return action in ELIGIBLE and action not in DENY


def facts_for_tool(tool_name: str, arguments: dict) -> dict | None:
    """Map an MCP tool call to rule facts, or None when it is not a single-recipient send/share (bulk, cc/bcc, lists...)."""
    short = tool_name.split(".")[-1]
    args = arguments or {}
    if short == "gmail_send":
        if any(args.get(k) for k in ("cc", "bcc")):
            return None
        a = normalize(args.get("to") if isinstance(args.get("to"), str) else "")
        return {"rule_action": "email.send_external", "recipient": a} if a else None
    if short == "drive_share":
        if str(args.get("role", "reader")).lower() != "reader":
            return None
        a = normalize(args.get("email") if isinstance(args.get("email"), str) else "")
        return {"rule_action": "file.share", "recipient": a} if a else None
    return None


def _row(r) -> Rule:
    return Rule(r["id"], r["action"], r["address"], r["description"] or "", r["created_at"], r["expires_at"], r["daily_cap"], r["uses_total"],
                r["uses_today"] if r["uses_day"] == time.strftime("%Y-%m-%d") else 0, r["last_used"], bool(r["revoked"]))


def create(action: str, address: str, *, days: int = DEFAULT_DAYS, daily_cap: int = DEFAULT_CAP, created_by: str = "founder", path: Path | None = None) -> Rule:
    if action in DENY or not is_eligible(action):
        raise PermissionError(f"{action} can never have a standing rule")
    a = normalize(address)
    if not a:
        raise ValueError("a standing rule needs one exact email address")
    days, cap = max(1, min(int(days), MAX_DAYS)), max(1, min(int(daily_cap), MAX_CAP))
    now = time.time()
    with _lock, _db(path) as c:
        made = c.execute("SELECT count(*) n FROM rules WHERE created_at > ?", (now - 86400,)).fetchone()["n"]
        if made >= MAX_CREATED_PER_DAY:
            raise PermissionError("too many standing rules created today")
        c.execute("UPDATE rules SET revoked=1 WHERE action=? AND address=? AND revoked=0", (action, a))   # one live rule per kind+address
        cur = c.execute("INSERT INTO rules (action, address, description, created_at, expires_at, daily_cap, created_by) VALUES (?,?,?,?,?,?,?)",
                        (action, a, f"{'Email' if action == 'email.send_external' else 'Share files (view only) with'} {a}", now, now + days * 86400, cap, created_by))
        return _row(c.execute("SELECT * FROM rules WHERE id=?", (cur.lastrowid,)).fetchone())


def list_rules(include_inactive: bool = False, path: Path | None = None) -> list[Rule]:
    try:
        with _lock, _db(path) as c:
            rows = [_row(r) for r in c.execute("SELECT * FROM rules ORDER BY id DESC")]
    except Exception as e:  # noqa: BLE001
        log.warning("standing rules unreadable: %s", e)
        return []
    return rows if include_inactive else [r for r in rows if r.active()]


def revoke(rule_id: int, path: Path | None = None) -> bool:
    with _lock, _db(path) as c:
        return c.execute("UPDATE rules SET revoked=1 WHERE id=? AND revoked=0", (rule_id,)).rowcount > 0


def revoke_all(path: Path | None = None) -> int:
    with _lock, _db(path) as c:
        return c.execute("UPDATE rules SET revoked=1 WHERE revoked=0").rowcount


def try_use(action: str, recipient: str | None, tainted: bool, path: Path | None = None) -> Rule | None:
    """The rule that lets this exact action proceed without asking, or None. Counts the use atomically. Never raises (fails closed)."""
    try:
        if tainted or not is_eligible(action):
            return None
        a = normalize(recipient or "")
        if not a:
            return None
        now, day = time.time(), time.strftime("%Y-%m-%d")
        with _lock, _db(path) as c:
            r = c.execute("SELECT * FROM rules WHERE action=? AND address=? AND revoked=0 AND expires_at>? ORDER BY id DESC LIMIT 1", (action, a, now)).fetchone()
            if r is None:
                return None
            today = r["uses_today"] if r["uses_day"] == day else 0
            if today >= r["daily_cap"]:
                return None
            c.execute("UPDATE rules SET uses_total=uses_total+1, uses_day=?, uses_today=?, last_used=? WHERE id=?", (day, today + 1, now, r["id"]))
            return _row(c.execute("SELECT * FROM rules WHERE id=?", (r["id"],)).fetchone())
    except Exception as e:  # noqa: BLE001 - unreadable store means no rule: the normal approval happens
        log.warning("standing rule check failed (falling back to approval): %s", e)
        return None
