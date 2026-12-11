# B1. Local knowledge index of Gmail, Drive and Calendar

**Effort:** L. **Depends on:** nothing to start (A3 lists its data flow; B3 measures its effect). **Enables:** [C3](C3-phone-digest.md), later semantic search.

## Goal
Answer "what did Kunal say about the offer letter", "which doc mentions the Baeit budget", "what is on my calendar next week" from a **local index in milliseconds**, offline, without hitting Google limits, in English, Hinglish and Hindi, while staying correct and private.

## Evidence
* Ours today: every mail/Drive question calls Google live (measured 2.3-2.8 s warm, 15 s after a restart); there is no content search across messages, only Gmail's own query language and Drive's name search.
* Theirs: connectors normalise to a `Document`, a pipeline de-duplicates, chunks and indexes into SQLite FTS5 (+ optional vectors), and `HybridSearch` fuses BM25 and cosine ranks (RRF) with metadata filters and thread context.
* **Measured (their code, no model, this PC):** 5,000 emails ingested in 0.9 s; re-ingesting 500 known emails added 0; search 1.5-7 ms; Devanagari, Hinglish and English queries each found same-language matches; cross-language did not (needs embeddings).

## Non-goals
Not a replacement for Gmail/Drive (they stay the source of truth); not an email client; no write-back; no indexing of attachments beyond text/PDF text in the first version.

## Architecture
```
Gmail ─┐                       ┌─> tool: knowledge_search (Jasper, Tier 1, read-only)
Drive ─┼─> sync workers ─> pipeline ─> storage/knowledge/knowledge.db ─┼─> email_fast / drive fast paths (index first, live fallback)
Cal   ─┘   (every 10 min)   (dedupe, chunk, redact)  (SQLite+FTS5)   ├─> C3 phone digest
                                                                       └─> API: status / search / resync / wipe / exclusions
```
Package `backend/python/knowledge/`:
| Module | Role |
|---|---|
| `types.py` | `Document` (doc_id, source, kind, title, author, participants, ts, thread_id, url, labels, content, metadata) |
| `store.py` | SQLite (WAL) schema + FTS5 + CRUD; `wipe()`, `stats()`, `vacuum()` |
| `chunker.py` | email: strip quoted replies and signatures, ~800-char chunks with overlap; docs: paragraph-aware; calendar: one chunk per event |
| `pipeline.py` | de-dupe by `doc_id` and content hash, chunk, redact key-like strings, write; optional `embedder` (cloud) fills vectors |
| `search.py` | BM25 (`bm25()`), recency boost, filters (person, time range, sources, labels), thread context, optional RRF with vectors |
| `sync_gmail.py` / `sync_drive.py` / `sync_calendar.py` | incremental sync using our existing Google clients; no new auth |
| `service.py` | background loop (APScheduler job), status, settings, exclusions, wipe |
| `tool.py` | the `knowledge_search` tool wrapper |
API (built; `/api/knowledge` was already taken by the knowledge-base feature, so this one lives at `/api/index`): `GET /api/index/status`, `POST /api/index/search`, `POST /api/index/sync`, `PUT /api/index/settings`, `POST|DELETE /api/index/exclusions`, `DELETE /api/index` (wipe). Phone: `GET|PUT|DELETE /remote/v1/index`, `POST /remote/v1/index/sync`.

**Built vs designed (2026-12-12):** everything above exists except PDF text extraction (Drive cannot export PDFs as text; PDFs are skipped), embeddings/RRF (waits for a provider choice) and the exclusions UI (API only). The index is **off by default**: switch it on with `PUT /api/index/settings {"enabled": true}` (or the phone screen); the first sync backfills 90 days in time-boxed passes every 10 minutes. Measured on this PC with synthetic mail (5,000 items, about 1.4 KB each, 10,000 chunks): ingest 7.5 s, unchanged re-ingest 6.3 s, search 26-128 ms, database 19 MB.

## Schema (SQLite)
* `documents(doc_id PK, source, kind, title, author, participants, ts, thread_id, url, labels, content_hash, indexed_at, deleted INTEGER)`
* `chunks(id PK, doc_id, idx, text, hash)`; FTS5 `chunks_fts(text, title, author)` with tokenizer `porter unicode61 remove_diacritics 2` (Devanagari words are matched exactly; English stemmed).
* `embeddings(chunk_id PK, space TEXT, vec BLOB)` (empty until a cloud embedding provider is chosen; `space` names provider+model so spaces never mix).
* `sync_state(source, key, value)` (last sync time, Gmail history id, Drive page token, backfill progress).
* `exclusions(kind, value)` (label, sender, folder id).

## Sync rules
* **Gmail:** first run backfills the last N days (default 90) in batches of 50 (batched API requests, already built in `gmail_service._fetch_metadata`), then every 10 minutes lists mail newer than the last sync (minus a 2-day overlap), fetches **only unknown ids** in full, and re-checks labels of the last 2 days to mark trashed/spam mail `deleted`. Body capped at 20,000 characters. Defaults exclude SPAM, TRASH and CATEGORY_PROMOTIONS (editable).
* **Drive:** files of type Doc, Sheet, text, PDF (exported text) modified since the last sync; capped at 40,000 characters per file; shared-drive and folder exclusions; trashed files marked deleted.
* **Calendar:** events from 30 days back to 60 days ahead, refreshed each sync (events change).
* Sync runs in a background thread/worker with a time budget per run, backs off on Google errors (`GoogleReauthRequired` pauses sync and reuses the existing reconnect flow), and **never** runs while a chat reply is being produced if the PC is under memory pressure.

## Using it in chat (speed without staleness)
* New tool `knowledge_search {query, person?, days?, sources?}` for Jasper (Tier 1). Results carry "indexed N min ago".
* `email_fast`: questions about *content* or *a sender over time* ("what did Kunal say about...", "emails about invoices") use the index first; questions that need **live state** ("unread", "latest", "today") still go live, and live results are written through to the index.
* Drive fast path: name/content search uses the index, then confirms existence live for the file it is about to open.
* If the index is empty, stale (> 30 min), disabled or locked, everything silently falls back to today's live behaviour.

## Privacy and security
* One file under `storage/knowledge/` (git-ignored), local only; no content leaves the PC through the index. Cloud embeddings, if enabled later, receive sanitised chunk text and are listed in A3.
* At-rest encryption is **not** provided by the app (no SQLCipher): it relies on disk encryption (BitLocker). The doc and the Settings screen say so plainly.
* Exclusions (labels, senders, Drive folders), a retention limit (default: keep 365 days) and a one-tap **wipe**. Backups skip the index unless you opt in.
* Secrets-like strings (API keys, long tokens) are redacted before storage. Content from the index is treated as **untrusted** by the existing taint logic when it reaches the model (an email can contain instructions).
* Only the signed-in founder's own mailbox; read-only Google scopes are already what sync needs.

## Failure modes
Google token expired -> sync pauses, reconnect card appears via the existing flow; index keeps serving what it has, marked stale. Corrupt DB -> detect on open, rename aside, rebuild by backfill. Disk full -> sync stops, health check alerts (B-series self-check probe). Huge mailbox -> backfill is resumable and rate-limited. Duplicate delivery -> idempotent by `doc_id`.

## Tests (all with fakes; no database, network or Google)
Store schema and FTS queries (English, Hinglish, Hindi); de-dupe and re-ingest; chunker (quoted replies, signatures, long bodies, Devanagari); filters (person, time, sources, labels); thread context; recency ranking; deleted handling; exclusions; wipe; redaction of key-like strings; Gmail sync against a fake service (backfill, incremental, overlap, trashed mail, reauth pause); Drive and Calendar sync against fakes; resumable backfill; performance guard (5,000 docs ingest < 5 s, search < 100 ms, generous thresholds); fallback behaviour of `email_fast` with the index missing/stale; API handlers; tool output format.

## Live checks (LIVE-CHECKLIST.md)
Backfill your real mailbox and compare counts for a date range; ask three questions that need old mail; confirm "latest/unread" still correct; check DB size and memory; wipe and confirm clean fallback; confirm Hindi/Hinglish senders and subjects are searchable.

## Acceptance
Content questions are answered from the index in under 100 ms of lookup time (test + measurement), the live fallback keeps working, wipe empties the store, and the full suites pass.

## Open questions for later
Embeddings provider choice ([docs/MEMORY_MODEL.md](../MEMORY_MODEL.md)); attachments; a Hindi-aware tokenizer if exact-word matching proves too weak; Outlook/IMAP if you add other mailboxes.
