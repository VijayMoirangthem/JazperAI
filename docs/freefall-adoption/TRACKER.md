# Tracker: Freefall adoption (Jazper Hands)

Status: `todo` -> `doing` -> `built` (code + unit tests) -> `verified` (checked live on this PC/phone). The commit hash is the proof.
Branch `claude/resource-aware-agents`. Nothing here is merged or deployed. **Nothing is switched on: the feature is off by default.**

| # | Phase | Design | Status | Commit | Tests | Live check still needed |
|---|---|---|---|---|---|---|
| F0 | Analysis, plan, decisions, copy log | [00](00-analysis.md), [01](01-decisions.md), [02](02-master-plan.md) | built | (this commit) | n/a | you answer F-D12 and F-D13 |
| F1 | Grammar, types, keys, events | 02 F1 | built | (this commit) | 8 ported + 28 new | |
| F2 | Capture, Windows input, kill switch | 02 F2 | built | (this commit) | 29 ported + 8 new; `python -m hands.doctor` ran live: 1 frame 1280x720 in ~100 ms warm (565 ms first), hook starts and stops | Esc-twice by hand; dry-run on a real app |
| F3 | Safety gate + decider | 02 F3 | built | 2026-12-18 | | gate, terminal, acting, decide/*, redact, selftest; 408 hands tests pass; gate needs Python 3.12 (selftest refuses 3.11.0) |
| F4 | Planner loop + session + provider | 02 F4 | todo | | | first real task in Notepad |
| F5 | Instant commands, open, app notes, tasks | 02 F5 | todo | | | |
| F6 | Jazper integration (tool, routes, consent, audit) | 02 F6 | todo | | | approval from the phone |
| F7 | Phone + desktop UI | 02 F7 | todo | | | STOP latency |
| F8 | Optional: Private mode, UIA, Guide, pointer, routines | 02 F8 | todo | | | |
| F9 | Verification + benchmark | 02 F9 | todo | | | |
