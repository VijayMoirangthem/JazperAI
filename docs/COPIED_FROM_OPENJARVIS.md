# Copied or adapted from OpenJarvis

Source: `Project_References/OpenJarvis` (Apache-2.0, https://github.com/open-jarvis/OpenJarvis, cloned 2026-12-12 at commit 5d8352a3).
Founder rule (CLAUDE.md): no licence restrictions; this short log exists only so anything can be swapped later if Jazper is ever distributed.
Keep their licence header on any file taken.

| Date | Their file | Our file | Copied / adapted / idea only |
|---|---|---|---|
| 2026-12-12 | src/openjarvis/agents/loop_guard.py | backend/python/agents/loop_guard.py | adapted (canonical-JSON hashing, per-request context var, fails open; Rust bridge, event bus and context compression dropped) |
| 2026-12-12 | src/openjarvis/security/ssrf.py | backend/python/core/ssrf.py | adapted (address classification and embedded-IPv4 handling only; resolve-all, IP pinning, manual redirects and caps are ours) |
| 2026-12-12 | security/data_boundary_audit.py | backend/python/core/data_boundaries.py | idea only (their scan is a config diagnostic; ours is a live flow report) |
| 2026-12-12 | evals/scorers/_checklist.py | backend/python/evalset/judge.py | idea only (yes/no checklist with reasons; prompt, parsing, caching, budget are ours) |
| 2026-12-12 | traces/ (TraceStore, TraceCollector, TraceAnalyzer) | backend/python/core/traces.py | idea only (their per-step traces; ours is one row per turn, no text) |
| 2026-12-12 | connectors/pipeline.py, tools/storage/sqlite_memory.py, hybrid search | backend/python/knowledge/ | idea only (SQLite FTS5 + BM25 + filters + RRF-ready; implementation is ours) |
| 2026-12-12 | tools/approval_store.py | backend/python/core/standing_rules.py | idea only (remembered decisions; ours are narrow, expiring, tainted-turn-proof standing rules) |
| 2026-12-12 | agents/morning_digest (digest + audio delivery) | backend/python/core/services/briefing_service.py, digest_store.py | idea only (our existing briefing now delivers to the phone and is spoken by the phone engine) |
| 2026-12-12 | skills/security.py (trust tiers, capability list) | backend/python/agents/skill_scan.py, skills.py | idea only (tiers and capability names are ours; scanner patterns are ours) |
| 2026-12-12 | skills parser (strict + tolerant pass) | backend/python/agents/skill_format.py | idea only (our own parser with hard size/character limits) |
| 2026-12-12 | speech/ (back-end registry) | backend/python/core/speech_backends.py | idea only (our chain, breaker and OpenAI-style adapter) |
| 2026-12-12 | operators/ (TOML specs, manager, state) | backend/python/operators/, config/operators/ | idea only (our strict schema, SQLite state, auto-pause, runs through run_bot) |
