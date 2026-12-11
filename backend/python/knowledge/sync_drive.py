"""Drive -> index: Docs, Sheets, Slides and text files changed since the last sync, text capped at 40,000 characters."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Protocol

from knowledge import pipeline
from knowledge.store import Store
from knowledge.types import Document

SRC = "drive"
GDOC, GSHEET, GSLIDES = "application/vnd.google-apps.document", "application/vnd.google-apps.spreadsheet", "application/vnd.google-apps.presentation"
KIND = {GDOC: "doc", GSHEET: "sheet", GSLIDES: "doc"}
FIRST_DAYS = 365
MAX_FILES_PER_RUN = 150


class DriveSource(Protocol):
    def changed(self, since_iso: str, page_token: str | None) -> tuple[list[dict], str | None]: ...   # files modified after since (incl. trashed flag)
    def read(self, file_id: str, mime: str) -> str | None: ...


def supported(mime: str) -> bool:
    return mime in KIND or mime.startswith("text/") or mime in ("application/json", "application/xml")


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s: str) -> float:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return 0.0


def run(store: Store, source: DriveSource, *, budget_s: float = 40.0, now: float | None = None) -> dict:
    t0, now = time.monotonic(), now or time.time()
    out = {"listed": 0, "added": 0, "updated": 0, "deleted": 0, "skipped": 0}
    excluded_folders = {v for k, v in store.exclusions("folder")}
    since = store.get_state(SRC, "last_sync") or iso(now - FIRST_DAYS * 86400)
    try:
        token, files = None, []
        while True:
            page, token = source.changed(since, token)
            files += page
            if not token or len(files) >= MAX_FILES_PER_RUN or time.monotonic() - t0 > budget_s:
                break
        trashed = [f"drive:{f['id']}" for f in files if f.get("trashed")]
        out["deleted"] = store.mark_deleted(trashed)
        docs = []
        for f in files:
            out["listed"] += 1
            mime = f.get("mimeType", "")
            if f.get("trashed") or not supported(mime) or excluded_folders & set(f.get("parents") or []):
                out["skipped"] += 1
                continue
            if time.monotonic() - t0 > budget_s:
                break
            text = source.read(f["id"], mime)
            owner = (f.get("owners") or [{}])[0]
            docs.append(Document(doc_id=f"drive:{f['id']}", source=SRC, kind=KIND.get(mime, "text"), title=f.get("name", ""),
                                 author=owner.get("displayName") or owner.get("emailAddress", ""), participants=owner.get("emailAddress", ""),
                                 ts=_parse(f.get("modifiedTime", "")), url=f.get("webViewLink", ""), content=text or "", metadata={"mime": mime}))
        c = pipeline.ingest(store, docs)
        out["added"], out["updated"] = c["added"], c["updated"]
        if len(files) < MAX_FILES_PER_RUN and not token:
            store.set_state(SRC, "last_sync", iso(now - 120))  # 2 minutes of overlap; unchanged items are skipped by hash
        else:  # more to do: move the cursor only to the newest file we handled so the next run continues
            newest = max((_parse(f.get("modifiedTime", "")) for f in files), default=0)
            if newest:
                store.set_state(SRC, "last_sync", iso(newest - 1))
        store.set_state(SRC, "last_error", None)
    except Exception as e:  # noqa: BLE001
        out["error"] = "reauth" if type(e).__name__ == "GoogleReauthRequired" else f"{type(e).__name__}: {str(e)[:120]}"
        store.set_state(SRC, "last_error", out["error"])
    store.set_state(SRC, "last_run", time.time())
    return out
