# Decisions (and why)

Each decision has a number so other docs can refer to it.

## D1. Adopt ideas and small pure-Python pieces; do not depend on the OpenJarvis package
Why: its memory store needs a native Rust extension (measured: 40 of its memory tests fail without it), parts are Mac/Linux-only (measured: Windows failures), and it is 181,000 lines we would have to track.
We copy or adapt specific modules (loop guard, chunker, RRF fusion, SSRF checks, skills parser, checklist judge) with their licence header and log each in `docs/COPIED_FROM_OPENJARVIS.md`.

## D2. The local knowledge index uses SQLite + FTS5 (a file under `storage/`), not Postgres
Why: (a) it works when Docker/Postgres is off, which on this PC is often; (b) it is fast: their identical design indexed 5,000 emails in 0.9 s and searched in 1.5-7 ms (measured); (c) its tests need no server;
(d) a mail copy is easier to wipe, exclude from backups and reason about as one file. Cost: a second storage engine in the project. Vectors (optional, cloud embeddings) are stored in the same file and searched by brute force, fine up to tens of thousands of chunks.

## D3. Search works without any model; embeddings are an optional upgrade
Why: cloud-only means embeddings cost money, need a key and send text away. Keyword search (BM25) already handles English, Hinglish and Hindi *within a language* (measured). Cross-language matching ("ऑफर लेटर" finding "offer letter")
needs embeddings, so the index has a vector column that stays empty until a provider is chosen (see `docs/MEMORY_MODEL.md`).

## D4. B2 is redesigned: "standing rules", not "remembered approvals"  *(the evidence changed the plan)*
Evidence from our own code: Tier 2 already proceeds automatically after a 5-second veto window (`core/hitl.py`), so remembering Tier-2 approvals would add almost nothing. The real friction is Tier 3, which by policy must always involve a human.
Decision: a tiny, explicit, founder-created **standing rule** for a short allowlist of Tier-3 actions (sending an email to a specific address, sharing a file read-only with a specific address), created only with biometric confirmation,
with expiry (30 days default, 90 max), a daily cap, a hard denylist (payments, filings, deploys, secrets, merges, bulk delete), no effect on any turn that touched untrusted content, and an audit record plus a phone notice on every use.

## D5. C3 extends the existing briefing service; it does not add a new digest agent
Evidence: `core/services/briefing_service.py` already collects calendar/email/jobs, formats with a model in Jazper's voice and keeps history, but **delivers through Telegram**, which you rejected. So C3 = deliver it to the phone
(notification + spoken audio + an in-app digest screen), switch it to the local index for speed, and support Hinglish/Hindi.

## D6. Licence handling
Apache-2.0 allows reuse. Your rule says no licence restrictions; we keep the copy log only so a file can be replaced if Jazper is ever distributed. Their licence header stays on copied files.

## D7. Privacy defaults for anything that stores personal content
Local-only files, no message text in traces, secrets-like strings redacted on write, a "wipe" action for each store, retention limits, and an entry in the data-boundary report (A3) for every place data can leave the PC.

## D8. SQLite for traces and standing rules too
Same reasons as D2. Both are small, written rarely or fire-and-forget, and must not depend on Docker.

## D9. Cloud judge for quality scoring is optional and budgeted
The keyword checks remain the fast, free first pass. The checklist judge (A2) runs on a limited subset nightly, with a token budget, and is skipped if the provider is rate-limited.

## D10. Skills: standard first, trust before import
Adopt the SKILL.md format (C1) but build the trust tiers (C2) before any importer can be switched on. Only the vetted Hermes set is imported at first; community libraries stay off until a review process exists.
