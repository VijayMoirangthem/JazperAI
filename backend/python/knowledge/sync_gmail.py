"""Gmail -> index. Backfill the last N days (resumable), then incremental with an overlap. `source` is injected, so this is tested with a fake."""
from __future__ import annotations

import time
from email.utils import getaddresses, parsedate_to_datetime
from typing import Protocol

from knowledge import pipeline
from knowledge.store import Store
from knowledge.types import Document

SRC = "gmail"
DEFAULT_EXCLUDED_LABELS = ("SPAM", "TRASH", "CATEGORY_PROMOTIONS")
BACKFILL_DAYS = 90
OVERLAP_DAYS = 2
PAGE = 50


class GmailSource(Protocol):
    def list_ids(self, query: str, page_token: str | None, max_results: int) -> tuple[list[str], str | None]: ...
    def fetch(self, ids: list[str]) -> list[dict]: ...   # normalised messages, see to_document


def label_term(label: str) -> str:
    lab = label.strip()
    low = lab.lower()
    if low in ("spam", "trash"):
        return f"-in:{low}"
    if low.startswith("category_"):
        return f"-category:{low[9:]}"
    return f'-label:"{lab}"'


def build_query(store: Store, after_ts: float) -> str:
    parts = [f"after:{int(after_ts)}"]
    labels = [v for k, v in store.exclusions("label")] or list(DEFAULT_EXCLUDED_LABELS)
    parts += [label_term(v) for v in labels]
    parts += [f"-from:{v}" for k, v in store.exclusions("sender")]
    return " ".join(parts)


def to_document(m: dict) -> Document:
    """m: {id, thread_id, subject, from, to, cc, date, internal_ms, body, labels:[..]}"""
    people = getaddresses([m.get("from", ""), m.get("to", ""), m.get("cc", "")])
    participants = " ".join(f"{n} {a}".strip() for n, a in people if a or n)
    ts = (m.get("internal_ms") or 0) / 1000.0
    if not ts and m.get("date"):
        try:
            ts = parsedate_to_datetime(m["date"]).timestamp()
        except (TypeError, ValueError):
            ts = 0.0
    return Document(doc_id=f"gmail:{m['id']}", source=SRC, kind="email", title=m.get("subject") or "(no subject)", author=m.get("from", ""),
                    participants=participants, ts=ts, thread_id=m.get("thread_id") or "", url=f"https://mail.google.com/mail/u/0/#all/{m['id']}",
                    labels=" ".join(m.get("labels") or []).upper(), content=m.get("body", ""))


def _excluded(store: Store, doc: Document) -> bool:
    for k, v in store.exclusions():
        v = v.lower()
        if k == "sender" and v and v in doc.author.lower():
            return True
        if k == "label" and v.upper() in doc.labels.split():
            return True
    return False


def run(store: Store, source: GmailSource, *, budget_s: float = 40.0, backfill_days: int = BACKFILL_DAYS, now: float | None = None) -> dict:
    """One bounded sync pass. Returns {listed, fetched, added, updated, deleted, backfill_done, error?}."""
    t0 = time.monotonic()
    now = now or time.time()
    out = {"listed": 0, "fetched": 0, "added": 0, "updated": 0, "deleted": 0, "backfill_done": store.get_state(SRC, "backfill_done") == "1"}
    try:
        if not out["backfill_done"]:
            cutoff = float(store.get_state(SRC, "backfill_cutoff") or 0) or now - backfill_days * 86400
            store.set_state(SRC, "backfill_cutoff", cutoff)
            query, token = build_query(store, cutoff), store.get_state(SRC, "backfill_page_token")
            while time.monotonic() - t0 < budget_s:
                ids, token = source.list_ids(query, token or None, PAGE)
                _take(store, source, ids, out)
                store.set_state(SRC, "backfill_page_token", token)
                if not token:
                    store.set_state(SRC, "backfill_done", "1")
                    store.set_state(SRC, "last_sync", now)
                    out["backfill_done"] = True
                    break
        else:
            last = float(store.get_state(SRC, "last_sync") or now)
            query, token, pages = build_query(store, last - OVERLAP_DAYS * 86400), None, 0
            while pages < 6 and time.monotonic() - t0 < budget_s:
                ids, token = source.list_ids(query, token, PAGE)
                _take(store, source, ids, out)
                pages += 1
                if not token:
                    break
            if not token:
                store.set_state(SRC, "last_sync", now)
            # mail that was trashed or marked spam recently disappears from the index
            gone, tok2 = [], None
            for _ in range(3):
                ids, tok2 = source.list_ids("(in:trash OR in:spam) newer_than:7d", tok2, 100)
                gone += [f"gmail:{i}" for i in ids]
                if not tok2:
                    break
            out["deleted"] = store.mark_deleted(gone)
        store.set_state(SRC, "last_error", None)
    except Exception as e:  # noqa: BLE001
        reauth = type(e).__name__ == "GoogleReauthRequired"
        out["error"] = "reauth" if reauth else f"{type(e).__name__}: {str(e)[:120]}"
        store.set_state(SRC, "last_error", out["error"])
    store.set_state(SRC, "last_run", time.time())
    return out


def _take(store: Store, source: GmailSource, ids: list[str], out: dict) -> None:
    out["listed"] += len(ids)
    known = store.known_ids(SRC, [f"gmail:{i}" for i in ids])
    new = [i for i in ids if f"gmail:{i}" not in known]
    if not new:
        return
    msgs = source.fetch(new)
    out["fetched"] += len(msgs)
    docs = [d for d in (to_document(m) for m in msgs) if not _excluded(store, d)]
    c = pipeline.ingest(store, docs)
    out["added"] += c["added"]
    out["updated"] += c["updated"]
