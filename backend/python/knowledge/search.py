"""Search the index: BM25 over chunks (title and author weighted), best chunk per document, recency boost, filters, thread context.
Works with no model at all; an embeddings provider can be added later (RRF fusion) without changing callers."""
from __future__ import annotations

import math
import re
import time

from knowledge.store import Store
from knowledge.types import Hit

_WORD = re.compile(r"[\wऀ-ॿ]+", re.U)
_STOP = frozenset("a an the of to in on for and or is are was were be been what which who whom did does do about from with that this my me i you it its at by as any all".split())
RECENCY_WEIGHT = 0.35       # a brand-new item scores up to 35% more than an old one with the same text match
RECENCY_HALF_LIFE_DAYS = 45


def terms(query: str) -> list[str]:
    seen, out = set(), []
    for w in _WORD.findall(query.lower()):
        if len(w) < 2 or w in _STOP or w in seen:
            continue
        seen.add(w)
        out.append(w)
    return out[:12]


def _match(ts: list[str], mode: str) -> str:
    quoted = ['"' + t.replace('"', "") + '"' for t in ts]
    return (" AND " if mode == "and" else " OR ").join(quoted)


def search(store: Store, query: str, *, person: str = "", days: float | None = None, sources: list[str] | None = None, labels: list[str] | None = None,
           limit: int = 8, thread_context: bool = False, now: float | None = None) -> list[Hit]:
    ts = terms(query)
    person = person.strip().lower()
    if not ts and not person:
        return []
    now = now or time.time()
    hits = _run(store, ts, "and", person, days, sources, labels, limit * 3, now) if ts else []
    if len(hits) < limit and len(ts) > 1:  # not enough exact matches: widen to any-term, ranked below
        extra = _run(store, ts, "or", person, days, sources, labels, limit * 3, now)
        have = {h.doc_id for h in hits}
        hits += [h for h in extra if h.doc_id not in have]
    if not ts and person:
        hits = _recent_by_person(store, person, days, sources, limit * 3, now)
    hits.sort(key=lambda h: -h.score)
    hits = hits[:limit]
    if thread_context and hits:
        hits = _add_thread(store, hits, limit)
    return hits


def _filters(person, days, sources, labels, now):
    where, args = ["d.deleted=0"], []
    if sources:
        where.append(f"d.source IN ({','.join('?' * len(sources))})")
        args += sources
    if days:
        where.append("d.ts >= ?")
        args.append(now - days * 86400)
    if person:
        where.append("(lower(d.author) LIKE ? OR lower(d.participants) LIKE ?)")
        args += [f"%{person}%", f"%{person}%"]
    for lab in labels or []:
        where.append("(' ' || d.labels || ' ') LIKE ?")
        args.append(f"% {lab.upper()} %")
    return where, args


def _run(store, ts, mode, person, days, sources, labels, cap, now) -> list[Hit]:
    where, args = _filters(person, days, sources, labels, now)
    sql = (
        "SELECT d.doc_id, d.source, d.kind, d.title, d.author, d.ts, d.url, d.thread_id, d.labels, "
        "snippet(chunks_fts, 0, '', '', ' ... ', 24) AS snip, bm25(chunks_fts, 1.0, 3.0, 2.0) AS rank "
        "FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid JOIN documents d ON d.doc_id = c.doc_id "
        f"WHERE chunks_fts MATCH ? AND {' AND '.join(where)} ORDER BY rank LIMIT ?"
    )
    try:
        with store.conn() as c:
            rows = c.execute(sql, [_match(ts, mode), *args, cap * 4]).fetchall()
    except Exception:  # noqa: BLE001 - a malformed MATCH or a locked file must never break a chat turn
        return []
    best: dict[str, Hit] = {}
    for r in rows:
        age_days = max(0.0, (now - (r["ts"] or 0)) / 86400) if r["ts"] else 3650.0
        boost = 1 + RECENCY_WEIGHT * math.exp(-age_days * math.log(2) / RECENCY_HALF_LIFE_DAYS)
        score = (-r["rank"]) * boost * (1.0 if mode == "and" else 0.6)
        h = best.get(r["doc_id"])
        if h is None or score > h.score:
            best[r["doc_id"]] = Hit(r["doc_id"], r["source"], r["kind"], r["title"] or "", r["author"] or "", r["ts"] or 0.0, r["url"] or "", r["thread_id"] or "",
                                    (r["snip"] or "").replace("\n", " ").strip(), score, r["labels"] or "")
    return list(best.values())


def _recent_by_person(store, person, days, sources, cap, now) -> list[Hit]:
    where, args = _filters(person, days, sources, None, now)
    with store.conn() as c:
        rows = c.execute(f"SELECT d.doc_id, d.source, d.kind, d.title, d.author, d.ts, d.url, d.thread_id, d.labels, "
                         f"(SELECT substr(text,1,160) FROM chunks WHERE doc_id=d.doc_id ORDER BY idx LIMIT 1) snip FROM documents d WHERE {' AND '.join(where)} "
                         f"ORDER BY d.ts DESC LIMIT ?", [*args, cap]).fetchall()
    return [Hit(r["doc_id"], r["source"], r["kind"], r["title"] or "", r["author"] or "", r["ts"] or 0.0, r["url"] or "", r["thread_id"] or "",
                (r["snip"] or "").replace("\n", " ").strip(), 1000.0 + (r["ts"] or 0) / 1e9, r["labels"] or "") for r in rows]


def _add_thread(store, hits: list[Hit], limit: int) -> list[Hit]:
    have = {h.doc_id for h in hits}
    extra: list[Hit] = []
    with store.conn() as c:
        for h in hits[:3]:
            if not h.thread_id:
                continue
            for r in c.execute("SELECT doc_id, source, kind, title, author, ts, url, thread_id, labels FROM documents WHERE thread_id=? AND deleted=0 ORDER BY ts LIMIT 6", (h.thread_id,)):
                if r["doc_id"] not in have:
                    have.add(r["doc_id"])
                    extra.append(Hit(r["doc_id"], r["source"], r["kind"], r["title"] or "", r["author"] or "", r["ts"] or 0.0, r["url"] or "", r["thread_id"] or "",
                                     "(same thread)", 0.0, r["labels"] or ""))
    return (hits + extra)[: limit + 6]
