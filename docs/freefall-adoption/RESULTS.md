# Results (Jazper Hands). Only measured things are listed as measured.

| What | Result | How |
|---|---|---|
| Whole loop on the real screen, scripted model, dry-run input | `done` in 1 turn, 4 input events recorded, ~0.72 s total, of which the first screen grab was ~560 ms (later grabs ~100 ms) | `python -m hands.smoke` on this PC (1920x1080 -> 1280x720) |
| Safety gate on Python 3.11.0 | **Unreliable**: `powershell -enc ...` not denied; 1,542 of ~20,000 parity texts change verdict | `hands/selftest.py`, parity fixture |
| Safety gate on Python 3.12.10 | parity fixture, never-laxer and Windows gate tests all pass | temp 3.12 venv |
| Whole non-db backend suite (Python 3.11 venv) | 1364 passed, 11 skipped (hands tests skip the engine-dependent checks there) | pytest, 2026-12-18 |
| Hands tests on Python 3.12 | 430 passed, 4 skipped (the regex sweep aside) | `backend/.venv312` |
| Regex timing sweep (`HANDS_SWEEP=1`) | many adversarial cases exceed Freefall's 10 ms caps on this PC (23 min run); a first run was distorted by the PC sleeping. No exponential growth was identified. Kept as an opt-in guard, not a gate | `tests/test_hands_gate_backtracking.py` |
| Real model planning latency, cost per task, accuracy on fixture tasks | **not measured**: needs your answer to F-D12 and a live run | |
| Esc-twice / Stop latency | **not measured live** (kill switch unit-tested; hook starts and stops live) | LIVE-CHECKLIST |

Nothing here is `verified` until the LIVE-CHECKLIST rows are ticked.

## Live checks on this PC, 2026-12-18 (scripted model unless stated; nothing but Notepad scratch tabs and a Tk test window were typed into)
| Check | Result |
|---|---|
| Instant `open Notepad` (no model) on the real PC | worked, ~0.7-1.0 s including the screen grab; goes through the gate and the Windows opener |
| `type "hello from Jazper Hands"` into Notepad | first try was DENIED ("the focused element is unknown"): the gate asks for any typed space when it cannot see the focus. Fixed by adding a Windows UI Automation focus reader (`act/uia.py`, F-D22). After that: allowed, typed |
| Typing accuracy | Tk text box: 0 mismatches in 12 x 212 characters, with and without the keyboard monitor, 15 and 30 ms gaps. Windows 11 Notepad: 2 of the first 4 runs turned a capital `H` into the next letter (`Hands` -> `aands`); 0 of the next 4 (15 and 30 ms). Not reproduced, cause not proven. Freefall documents the same Notepad flakiness. The run's own verification and your review of typed text are the safeguard |
| Esc twice during a `wait` | stopped (`reason='Esc pressed twice'`). A first run took 1.4 s because `wait` was one uninterruptible sleep; now sliced, stop in ~0.2 s |
| Tier-3 approval through the REAL database | start -> `awaiting_approval`; a Tier-3 `computer.control` card was written to `shared.hitl_requests`; approving it ran the task; audit rows `hands-start` / `hands-end` written |
| `/api/hands/*` through the real app | all routes behave (refusals in order: off, bad model pin, no consent); the remote guard answers 403 to any non-local request and `/remote/v1/hands*` needs a device token (401 without) |
| Real cloud model, SYNTHETIC picture only (no screen of yours was sent) | Groq `qwen/qwen3.8-27b` reads images (it read the text on a button) but took ~16 s per planning turn, clicked at the wrong place on a mock window (it missed the Save button by ~270 px vertically), and then hit the free-tier rate limit. **Not good enough as the planner.** Groq has no other vision model on this account (11 models listed). `opencode:nemotron-3.5-super-vl-free` answered 429 (free limit). Faster/stronger options are paid (e.g. `gpt-6-luna`): your decision (F-D12) |
| Strict provider on a failing model | error returned ("the chosen model is unavailable" / HTTP 429), never a silent switch to another provider |
| Backend DB tests with Docker up | 76 passed, 4 failed. The 4 (`test_llm::test_default_router_without_key...`, `test_supervisor::test_directive_endpoint`, `test_bot_registry::test_create_message_disable_flow`, `test_perf_enforcement::...activation_flow`) fail the same way on the commit before Hands (4ee49b8): the opencode CLI provider exits with an error. Not caused by this work |


## Free vision models (2026-12-18)
- Zen API free models: HTTP 429 outside the OpenCode app (all 10). Groq: only qwen/qwen3.8-27b reads pictures (slow, off-target).
- **Route that works: the OpenCode CLI** (`opencode run -m ... -f picture`), the founder's own opencode login (it also holds OpenRouter and Nvidia keys). `core/llm/cli_engine.py` now passes the newest picture as `-f`, runs one CLI call at a time (opencode's SQLite gives "database is locked" otherwise).
- Providers: `opencode-cli` (Zen free models, added muse-ember-1.1-free, hy4-flash-free, mimo-v2.6-flash-free) and `opencode-or` (OpenRouter `:free`, e.g. nvidia/nemotron-3.5-super-vl:free).
- Made-up-window test: muse-ember-1.1-free hit Save, 0 px miss, "accurate but slow" ~28-30 s/turn; hy4-flash-free hit, ~26 s/turn. nemotron-3.5-super-vl (real vision) hit twice early but failed later on upstream outages ("content safety screening unavailable", "endpoint unavailable"). gemma-4-31b:free rate limited.
- Free = slow (about 15-30 s per model call, several calls per turn). Usable for simple tasks, not "instant".
- Setup done on the founder's delegation: Hands enabled, vision+decider model `opencode-cli:muse-ember-1.1-free`, screen consent for `opencode-cli` (revocable in the Hands panel). The real-screen run still needs the founder's Tier-3 approval card; not run by me.
