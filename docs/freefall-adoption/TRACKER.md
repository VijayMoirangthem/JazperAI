# Tracker: Freefall adoption (Jazper Hands)

Status: `todo` -> `doing` -> `built` (code + unit tests) -> `verified` (checked live on this PC/phone). The commit hash is the proof.
Branch `claude/resource-aware-agents`. Nothing here is merged or deployed. **Nothing is switched on: the feature is off by default.**

| # | Phase | Design | Status | Commit | Tests | Live check still needed |
|---|---|---|---|---|---|---|
| F0 | Analysis, plan, decisions, copy log | [00](00-analysis.md), [01](01-decisions.md), [02](02-master-plan.md) | built | 8cca0aa | n/a | you answer F-D12 (model) |
| F1 | Grammar, types, keys, events | 02 F1 | built | 4d6b14d | 8 ported + 28 new | |
| F2 | Capture, Windows input, kill switch | 02 F2 | built | 82c2474 | 29 ported + 8 new; `python -m hands.doctor` ran live: 1 frame 1280x720 in ~100 ms warm (565 ms first), hook starts and stops | Esc-twice by hand; dry-run on a real app |
| F3 | Safety gate + decider | 02 F3 | built | e6a0957 | ~330 ported (gate rounds, bypasses, parity fixture of ~20,000 texts, backtracking) + selftest; 408 hands tests pass. Gate rules need Python 3.12: `selftest` refuses 3.11.0 (F-D15) | run the backend on 3.12 |
| F4 | Planner loop + session + provider | 02 F4 | built, live-checked in part (RESULTS.md) | 12a1e04 | session: 10 tests (fake screen + scripted model: finish, stop, sensitive window, action limit, confirm failure = no, instant, app notes, opener). `python -m hands.smoke` ran the whole loop on the REAL screen with a scripted model and dry-run input: 4 events recorded, ~0.7 s total (562 ms of it the first screen grab) | first real task in Notepad with a real model |
| F5 | Instant commands, open, app notes, tasks | 02 F5 | built | 12a1e04 | instant ("scroll down" with no model call), Windows `open` (act/opener.py, vetted names/links only), per-app notes (API + desktop UI), task store (copied) | `open "Chrome"` live |
| F6 | Jazper integration (tool, routes, consent, audit) | 02 F6 | built | 12a1e04 | screen frames go to the consented provider ONLY (new `TieredRouter.stream_pinned`: no tier fallback; the risk check uses the same provider); 11 service tests: off by default, each refusal, Tier-3 approval, denial starts nothing, tainted turn refused, phone switch, daily cap, busy, withdraw while waiting, unsafe regex engine, history, boundary flow; `computer.control`/`computer.action` Tier 3 and on the NEVER list; routes snapshot refreshed; outbound guard updated | approval from the phone |
| F7 | Phone + desktop UI | 02 F7 | built (desktop: checklist, model list, Test; Android rebuild later) | 12a1e04 | phone: `Control my PC` screen + 4 util tests, tsc clean; desktop: `Control my PC` panel (tsc clean) | STOP latency; Android rebuild for the new screen |
| F8 | Optional: Private mode, UIA, Guide, pointer, routines | 02 F8 | not built (decided) | | | see "F8" below |
| F9 | Verification + benchmark | 02 F9 | partly: [RESULTS.md](RESULTS.md) | | smoke run measured; live model benchmark needs F-D12 | all of LIVE-CHECKLIST |

## F8 (optional items) - what was and was not built, and why
- **UI Automation element tables** (`#N` ids): not built. Freefall's version is a macOS Accessibility reader; a Windows UIA reader is new work. Pixel coordinates work and are gated; add later if live checks show mis-clicks.
- **Guide mode / pointer / drawing**: not built. They need an overlay window on the screen that we do not have; the model can still `say` (shown in the task log).
- **Private mode / Background mode**: macOS-only ideas (input to one app's process). Not applicable on Windows.
- **Routines** (recurring tasks): Jazper already has operators and the scheduler (C5); a "computer" operator could call `hands.service.start` later. Not built, to keep every start behind a human approval.
- **MCP server for Hands**: not built; Jazper's own tool (`computer`) is the entry point.
- **Speech/voice, local models**: dropped (F-D14).
