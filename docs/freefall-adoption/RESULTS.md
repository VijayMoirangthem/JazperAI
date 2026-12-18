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
