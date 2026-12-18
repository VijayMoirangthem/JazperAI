# Results (Jazper Hands). Only measured things are listed as measured.

| What | Result | How |
|---|---|---|
| Whole loop on the real screen, scripted model, dry-run input | `done` in 1 turn, 4 input events recorded, ~0.72 s total, of which the first screen grab was ~560 ms (later grabs ~100 ms) | `python -m hands.smoke` on this PC (1920x1080 -> 1280x720) |
| Safety gate on Python 3.11.0 | **Unreliable**: `powershell -enc ...` not denied; 1,542 of ~20,000 parity texts change verdict | `hands/selftest.py`, parity fixture |
| Safety gate on Python 3.12.10 | parity fixture, never-laxer and Windows gate tests all pass | temp 3.12 venv |
| Hands tests | see TRACKER (hands suite and service/session tests) | pytest |
| Real model planning latency, cost per task, accuracy on fixture tasks | **not measured**: needs your answer to F-D12 and a live run | |
| Esc-twice / Stop latency | **not measured live** (kill switch unit-tested; hook starts and stops live) | LIVE-CHECKLIST |

Nothing here is `verified` until the LIVE-CHECKLIST rows are ticked.
