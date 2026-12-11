"""Knowledge index service: settings, background sync, status, search entry points, wipe. Everything fails soft: if the index is off, empty,
stale or broken, callers get `None`/[] and use today's live behaviour."""
from __future__ import annotations

import asyncio
import logging
import time

from knowledge import search as ks
from knowledge import sync_calendar, sync_drive, sync_gmail
from knowledge.store import Store
from knowledge.types import Hit

log = logging.getLogger("jasper.knowledge")
STORE = Store()
SOURCES = ("gmail", "drive", "calendar")
STALE_AFTER_S = 30 * 60
MIN_FREE_MB = 1200
DEFAULTS = {"enabled": "0", "retention_days": "365", "backfill_days": "90"}
_lock = asyncio.Lock()
_backoff: dict[str, tuple[float, int]] = {}   # source -> (not before, consecutive failures)


# ---- settings (kept in the index file itself, so wipe/backup treat them together) ----
def setting(key: str) -> str:
    return STORE.get_state("settings", key, DEFAULTS.get(key, "")) or DEFAULTS.get(key, "")


def configure(**kw) -> dict:
    for k, v in kw.items():
        if k in DEFAULTS and v is not None:
            if k in ("retention_days", "backfill_days"):
                v = max(7, min(int(v), 3650))
            STORE.set_state("settings", k, "1" if v is True else "0" if v is False else v)
    return {k: setting(k) for k in DEFAULTS}


def enabled() -> bool:
    return setting("enabled") == "1"


# ---- state ----
def _age(source: str) -> float | None:
    v = STORE.get_state(source, "last_sync")
    try:
        return time.time() - float(v)
    except (TypeError, ValueError):
        return None   # Drive stores an ISO time: use last_run instead
    

def _last_run_age(source: str) -> float | None:
    v = STORE.get_state(source, "last_run")
    return None if v is None else time.time() - float(v)


def status() -> dict:
    """Names, counts and times only. Never content."""
    st = STORE.stats()
    srcs = {}
    for s in SOURCES:
        age = _last_run_age(s)
        srcs[s] = {"last_run_s_ago": None if age is None else int(age), "error": STORE.get_state(s, "last_error"),
                   "documents": st["documents"].get(s, 0)}
    srcs["gmail"]["backfill_done"] = STORE.get_state("gmail", "backfill_done") == "1"
    return {"enabled": enabled(), "sources": srcs, "total_documents": st["total"], "chunks": st["chunks"], "embeddings": st["embeddings"],
            "size_mb": round(st["bytes"] / 1e6, 1), "oldest_mail": st["oldest_mail"], "newest_mail": st["newest_mail"],
            "retention_days": int(setting("retention_days")), "backfill_days": int(setting("backfill_days")),
            "exclusions": [{"kind": k, "value": v} for k, v in STORE.exclusions()],
            "encryption": "none (relies on disk encryption such as BitLocker)"}


def usable(source: str | None = None) -> bool:
    """True when the index may answer: enabled, has documents, and was synced recently. Otherwise callers go live."""
    if not enabled():
        return False
    try:
        for s in ([source] if source else ["gmail"]):
            age = _last_run_age(s)
            if age is None or age > STALE_AFTER_S or STORE.get_state(s, "last_error") == "reauth":
                if s == "gmail" or source:
                    return False
        return STORE.stats()["total"] > 0
    except Exception:  # noqa: BLE001
        return False


def freshness_text(source: str = "gmail") -> str:
    age = _last_run_age(source)
    if age is None:
        return "never synced"
    return f"synced {int(age // 60)} min ago" if age >= 90 else "synced just now"


# ---- search ----
def search(query: str, *, person: str = "", days: float | None = None, sources: list[str] | None = None, limit: int = 8, thread_context: bool = False) -> list[Hit]:
    try:
        return ks.search(STORE, query, person=person, days=days, sources=sources, limit=limit, thread_context=thread_context)
    except Exception as e:  # noqa: BLE001
        log.warning("knowledge search failed: %s", e)
        return []


# ---- sync ----
def _free_mb() -> int:
    try:
        import psutil
        return int(psutil.virtual_memory().available / 1048576)
    except Exception:  # noqa: BLE001
        return 1 << 30


def _blocked(source: str) -> bool:
    nb, _ = _backoff.get(source, (0.0, 0))
    return time.time() < nb


def _note(source: str, res: dict) -> None:
    if res.get("error") and res["error"] != "reauth":
        _, n = _backoff.get(source, (0.0, 0))
        _backoff[source] = (time.time() + min(3600, 60 * 2 ** n), n + 1)
    elif res.get("error") == "reauth":
        _backoff[source] = (time.time() + 1800, 1)   # nothing to do until Google is reconnected; the app already shows that card
    else:
        _backoff.pop(source, None)


def sync_once_blocking(sources: tuple[str, ...] = SOURCES, budget_s: float = 40.0) -> dict:
    """The actual sync (blocking). Called in a worker thread."""
    out: dict = {}
    from knowledge import google_sources as gs
    if "gmail" in sources and not _blocked("gmail"):
        try:
            out["gmail"] = sync_gmail.run(STORE, gs.RealGmail(), budget_s=budget_s, backfill_days=int(setting("backfill_days")))
        except Exception as e:  # noqa: BLE001 - e.g. no account connected
            out["gmail"] = {"error": "reauth" if type(e).__name__ == "GoogleReauthRequired" else f"{type(e).__name__}: {str(e)[:100]}"}
            STORE.set_state("gmail", "last_error", out["gmail"]["error"])
            STORE.set_state("gmail", "last_run", time.time())
        _note("gmail", out["gmail"])
    if "drive" in sources and not _blocked("drive"):
        try:
            out["drive"] = sync_drive.run(STORE, gs.RealDrive(), budget_s=budget_s)
        except Exception as e:  # noqa: BLE001
            out["drive"] = {"error": f"{type(e).__name__}: {str(e)[:100]}"}
            STORE.set_state("drive", "last_error", out["drive"]["error"])
            STORE.set_state("drive", "last_run", time.time())
        _note("drive", out["drive"])
    if "calendar" in sources and not _blocked("calendar"):
        out["calendar"] = sync_calendar.run(STORE, gs.real_calendar_events)
        _note("calendar", out["calendar"])
    days = int(setting("retention_days"))
    if days:
        STORE.purge_older_than(days)
    return out


async def sync_job(force: bool = False) -> dict:
    """Scheduler entry (every 10 minutes). Skips when disabled, when the PC is short of memory, or when a sync is already running."""
    if not (enabled() or force):
        return {"skipped": "disabled"}
    if _free_mb() < MIN_FREE_MB:
        return {"skipped": "low memory"}
    if _lock.locked():
        return {"skipped": "already running"}
    async with _lock:
        t0 = time.monotonic()
        res = await asyncio.to_thread(sync_once_blocking)
        res["took_s"] = round(time.monotonic() - t0, 1)
        return res


async def wipe() -> dict:
    async with _lock:
        await asyncio.to_thread(STORE.wipe)
    _backoff.clear()
    return {"wiped": True}


def add_exclusion(kind: str, value: str) -> dict:
    if kind not in ("label", "sender", "folder") or not value.strip():
        raise ValueError("kind must be label, sender or folder, with a value")
    STORE.add_exclusion(kind, value)
    v = value.strip()
    if kind == "sender":    # remove what is already indexed from that sender
        STORE.purge_excluded("gmail", "lower(author) LIKE ?", [f"%{v.lower()}%"])
    elif kind == "label":
        STORE.purge_excluded("gmail", "(' ' || labels || ' ') LIKE ?", [f"% {v.upper()} %"])
    return {"ok": True}


def remove_exclusion(kind: str, value: str) -> dict:
    STORE.remove_exclusion(kind, value)
    return {"ok": True}
