"""Documents in -> clean, redacted, chunked, de-duplicated rows in the store. The optional embedder is only used when a cloud provider is chosen."""
from __future__ import annotations

import hashlib

from knowledge.chunker import chunk_text, clean_email_body, redact
from knowledge.store import Store
from knowledge.types import Document

EMAIL_LIMIT = 20_000
DOC_LIMIT = 40_000


def prepare(doc: Document) -> tuple[list[str], str]:
    """(chunks, content_hash). The hash covers what is searchable, so unchanged items are skipped cheaply."""
    if doc.kind == "email":
        body = clean_email_body(doc.content or "", EMAIL_LIMIT)
    elif doc.kind == "event":
        body = (doc.content or "").strip()[:4000]
    else:
        body = (doc.content or "").strip()[:DOC_LIMIT]
    body = redact(body)
    head = redact(f"{doc.title}\n{doc.author}\n{doc.participants}\n{doc.labels}")
    chunks = chunk_text(body) or [""]  # a document with no text is still findable by title/author
    h = hashlib.sha256((head + "\x00" + "\x01".join(chunks) + f"\x00{doc.ts}").encode("utf-8")).hexdigest()[:32]
    return chunks, h


def ingest(store: Store, docs: list[Document], embedder=None) -> dict:
    counts = {"added": 0, "updated": 0, "unchanged": 0, "skipped": 0}
    items = []
    for d in docs:
        if not d.doc_id or not d.source:
            counts["skipped"] += 1
            continue
        d.title = redact(d.title or "")[:300]
        chunks, h = prepare(d)
        items.append((d, chunks, h))
    for i in range(0, len(items), 200):
        for res in store.upsert_many(items[i:i + 200]):
            counts[res] += 1
    return counts
