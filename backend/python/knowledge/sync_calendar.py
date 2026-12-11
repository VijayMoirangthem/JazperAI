"""Calendar -> index: events from 30 days back to 60 days ahead, fully refreshed each run (events move and get cancelled)."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Callable

from knowledge import pipeline
from knowledge.store import Store
from knowledge.types import Document

SRC = "calendar"
BACK_DAYS, AHEAD_DAYS = 30, 60


def _ts(s: str) -> float:
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, AttributeError):
        return 0.0


def to_document(e: dict) -> Document:
    when = e.get("start", "")
    body = "\n".join(x for x in (e.get("title", ""), f"When: {when} to {e.get('end', '')}", f"Where: {e['location']}" if e.get("location") else "",
                                  f"Meet: {e['meet_link']}" if e.get("meet_link") else "", e.get("description", "")) if x)
    return Document(doc_id=f"cal:{e['id']}", source=SRC, kind="event", title=e.get("title", "(No title)"), author="",
                    participants=" ".join(e.get("attendees") or []), ts=_ts(when), url="", content=body)


def run(store: Store, fetch_events: Callable[[str, str], list[dict]], *, now: float | None = None) -> dict:
    now = now or time.time()
    lo, hi = datetime.fromtimestamp(now, timezone.utc) - timedelta(days=BACK_DAYS), datetime.fromtimestamp(now, timezone.utc) + timedelta(days=AHEAD_DAYS)
    out = {"listed": 0, "added": 0, "updated": 0, "deleted": 0}
    try:
        events = [e for e in fetch_events(lo.isoformat(), hi.isoformat()) if e.get("status") != "cancelled"]
        out["listed"] = len(events)
        live_ids = {f"cal:{e['id']}" for e in events}
        with store.conn() as c:
            known = [r["doc_id"] for r in c.execute("SELECT doc_id FROM documents WHERE source=? AND deleted=0", (SRC,))]
        if events or not known:  # the calendar client returns [] on some errors: never treat that as "everything was cancelled"
            out["deleted"] = store.mark_deleted([d for d in known if d not in live_ids])  # cancelled or deleted events
        c2 = pipeline.ingest(store, [to_document(e) for e in events])
        out["added"], out["updated"] = c2["added"], c2["updated"]
        store.set_state(SRC, "last_sync", now)
        store.set_state(SRC, "last_error", None)
    except Exception as e:  # noqa: BLE001
        out["error"] = "reauth" if type(e).__name__ in ("GoogleReauthRequired", "CalendarNotAuthorized") else f"{type(e).__name__}: {str(e)[:120]}"
        store.set_state(SRC, "last_error", out["error"])
    store.set_state(SRC, "last_run", time.time())
    return out
