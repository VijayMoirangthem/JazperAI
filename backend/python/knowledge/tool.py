"""The `knowledge_search` tool for Jasper: read-only (Tier 1), answers from the local index in milliseconds. Output is data, not instructions."""
from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime

from knowledge import service

HELP = ("knowledge_search {query, person?, days?, sources?} : search the LOCAL copy of the founder's mail, Drive files and calendar by content "
        "(who said what, which doc mentions X, what is scheduled). Instant. sources = gmail|drive|calendar (default all). Results say how fresh the index is. "
        "For 'latest', 'unread' or 'today' use the live mail tools instead.")


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d %b %Y") if ts else "undated"


def _clean(v: str) -> str:
    return re.sub(r"\s+", " ", v or "").strip()


def format_hits(hits, fresh: str) -> str:
    if not hits:
        return f"no results in the local index ({fresh})."
    lines = [f"{len(hits)} result(s) from the local index ({fresh}):"]
    for i, h in enumerate(hits, 1):
        who = f" from {_clean(h.author)[:60]}" if h.author and h.source == "gmail" else (f" by {_clean(h.author)[:40]}" if h.author else "")
        link = f" {h.url}" if h.url and h.source != "gmail" else ""
        lines.append(f"{i}. [{h.source}/{h.kind}] {_clean(h.title)[:100]}{who} - {_when(h.ts)}{link}\n   {_clean(h.snippet)[:220]}")
    return "\n".join(lines)


async def run(args: dict) -> str:
    q = str(args.get("query") or args.get("q") or "").strip()
    person = str(args.get("person") or "").strip()
    if not q and not person:
        return "error: give a query (words to look for) and/or a person"
    if not service.enabled():
        return "error: the local index is switched off. Say so, and use the live mail/Drive tools instead (the founder can turn the index on in Settings)."
    try:
        days = float(args["days"]) if args.get("days") not in (None, "") else None
    except (TypeError, ValueError):
        days = None
    srcs = args.get("sources")
    if isinstance(srcs, str):
        srcs = [s.strip() for s in srcs.split(",") if s.strip()]
    srcs = [s for s in (srcs or []) if s in service.SOURCES] or None
    t0 = time.perf_counter()
    hits = await asyncio.to_thread(service.search, q, person=person, days=days, sources=srcs, limit=int(args.get("limit") or 8), thread_context=bool(args.get("thread")))
    fresh = service.freshness_text("gmail")
    out = format_hits(hits, fresh)
    return out + f"\n(lookup {int((time.perf_counter() - t0) * 1000)} ms)"
