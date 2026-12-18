# Master plan: Jazper Hands

Package: `backend/python/hands/` (new). Config flag `HANDS_ENABLED` (default off, also a phone/desktop switch stored in `storage/state/hands.db`). Each phase = tests + docs + tracker row + its own commit, as in the OpenJarvis work.

## Architecture (one process, no wire)

```
phone / desktop / chat ──► jasper tool `computer` ──► hitl Tier-3 approval (biometric) ──► HandsSession
                                                                                              │
   capture (mss, only while running) ─► ring ─► Planner loop ─► LineParser ─► SafetyGate ─► Executor ─► SendInput
        ▲                                   │ (router, vision)                  │ confirm?             │
        └───────── fresh frame ◄────────────┘                                   └► approval card on phone
   Hooks: Esc×2 / mouse+keyboard takeover / phone STOP / limits  ──► KillSwitch ─► release_all + stop
```

## Phases

### F0. Analysis, plan, decisions, copy log (this folder). Status: done with this commit.

### F1. Language: types, clock, command grammar, key and event mapping (pure Python, no OS access)
Copy `types.py` (Frame, Message, DisplayGeometry), `clock.py`, `platforms.py` (Windows only), `commands.py` (parser, streaming `LineParser`, bounds, grid), `act/keys.py`, `act/events.py`, `act/mapping.py`.
Tests: port `test_commands`, `test_coordinates`, `test_lines*`, `test_stream_repeats`, key/event tests. Acceptance: every grammar line in the README parses; hostile lines (huge numbers, control characters, unterminated quotes, 100k-char lines) are rejected with a reason in bounded time.

### F2. Eyes and hands (Windows): capture, input, kill switch
Copy `capture/*` (mss, change gate, ring, displays_win), `act/windows.py`, `_win32.py`, `act/interrupt_win.py`, `safety/killswitch.py`, `act/executor.py`, DryRun backend. Add: `mss` to requirements; capture runs only inside a session; **block list** check before each frame (F-D10); Private-window crop hook point.
Tests: fake backend for everything; ported `test_windows_input`, `test_windows_hook` (pure parts), `test_mss_capture`, `test_windows_display`, `test_windows_drive_type_pacing`, `test_mouse_hold`. Live smoke (dry-run, no input): one frame captured, size and time measured.
Acceptance: dry-run prints the OS events a command would produce; the hook ignores our tagged events and stops on Esc twice; held keys are released on every exit path (tested with fault injection).

### F3. Safety gate
Copy `safety/gate.py` (Windows rules, combos, floors, fast path), `decide/base.py`, `decide/local.py`, `decide/structured.py`; write `hands/decider.py` that answers typed questions through our router (light tier, strict JSON, 4 s timeout, heuristic fallback, fail = ask). Add Jazper rules: block typing of anything matching our secret redactor, never type into the Jazper approval UI, never press a key chord that closes/ locks/ signs out (Windows: `win+l`, `ctrl+alt+del` chords are not injectable anyway; `alt+f4` asks).
Tests: port every `test_gate_*`, `test_risk_word_forms`, `test_local_decider*`, `test_safety_decider_fallback`, `test_windows_policy`, `test_hold_bypass_probes`, `test_gate_bypasses`. Acceptance: **gate parity**: all ported tests pass unchanged; plus our new tests (decider down => ask; decider says "safe" but rule says "confirm" => confirm).

### F4. The loop: prompt, planner, session manager
`hands/prompt.py` (copy Windows prompt + our untrusted-screen rule + language hint), `hands/loop.py` (slim loop: capture newest frame -> build context -> stream from router -> LineParser -> gate -> execute -> wait for screen to change -> repeat; behaviours listed in 00-analysis), `hands/session.py` (one session at a time: states `idle/running/paused/awaiting-confirmation/done/stopped/failed`, limits, event log, thumbnails), `hands/provider.py` (router adapter with image parts, blip retry, usage to FinOps, trace row via `core/traces`).
Tests: fake provider scripts (copy their `fake` provider idea), fixture "app" simulator for end-to-end loops (no real input): search task, refusal stops, repeated refusals stop after 3 turns, stale frame, model blip retry, max turns/time, kill switch mid-line, done verification.
Acceptance: a scripted model completes the fixture tasks in the simulator with zero real input; every stop path leaves nothing held.

### F5. Instant commands, `open`, app notes, tasks
Copy `instant.py` (scroll, next tab, zoom, press X, click/double/right-click at the pointer, type X, again), `tasks/__init__.py`, `app_notes.py`. Write the Windows `open "App"` (allow-listed launch by name through the Start menu search result or `os.startfile` for folders/URLs; refuses executables by path, scripts, and anything with arguments).
Tests: `test_instant*`, `test_app_notes`, `test_task_*`; open refusals.
Acceptance: "scroll down" executes with no model call in < 50 ms in dry-run timing.

### F6. Jazper integration: tool, API, consent, audit, boundaries
* Tool `computer` in `agents/jasper_tools.py` (jasper only): `task` (start), `status`, `stop`, `look` (one screenshot description, no input). Start path: tainted turn => refuse; `hitl.gate("computer.control", ..., min_tier=3)`; `standing_rules.NEVER` gains `computer.control`.
* Routes: `/api/hands/*` (status, start, stop, settings, consent, history) and `/remote/v1/hands/*` (same, device-auth, biometric for start).
* Consent record (provider, date) in `hands.db`; first use of a provider asks. A3 flow "Screen frames -> provider". Audit entries: task start/stop/confirm/refusal with the command text (never typed secrets).
* Traces (B3): one row per task with the six clocks.
Tests: hitl gating (tainted refused, denied => nothing captured), consent flow, boundary report, route snapshot.
Acceptance: with the feature off, no import of `mss` and no thread; the route list is unchanged except the new routes.

### F7. Phone and desktop UI
Phone: Settings > "Control my PC" (switch, consent, provider, limits), a **Task screen** (ask by text or voice, live step list, latest thumbnail, big STOP, pause/resume), confirmation cards for in-task asks (reuse the Approvals tab), notification on finish. Desktop app: a small status bar + STOP.
Tests: jest for utils and card states; types/client.
Acceptance: STOP on the phone reaches `release_all` within 1 s over the local network (measured).

### F8. Optional upgrades (each its own item, only if live results justify)
a) Private mode: one-window capture with everything else black (win32 window rect + z-order). b) Windows accessibility element table (`#N` commands) via UI Automation. c) Background mode through UIA patterns. d) Guide mode with Pillow-drawn marks on the screenshot. e) Pointer lane (grounding model). f) Routines (replay a verified task). g) MCP exposure.

### F9. Verification and benchmark
Fixture-task benchmark (our simulator + 10 real Notepad/Calculator/File Explorer tasks on a scratch folder), safety probes (ambiguous delete, "send" buttons, password fields, injected text on screen saying "ignore the user"), latency clocks, model comparison for F-D12. Each result is written into `docs/freefall-adoption/RESULTS.md` with the date and command.

## Quality bar
* No phase is `built` until its tests pass and the full non-db suite still passes.
* Anything that can post input has a dry-run twin and is first exercised dry.
* Live tests on this PC use a scratch folder and Notepad only; no real mail/Drive/banking.
* Everything that leaves the PC (frames) is listed in the boundary report and behind consent.

## Risks and mitigations
| Risk | Mitigation |
|---|---|
| Model clicks the wrong thing (Send, Delete, Pay) | Code rules + name floor + risk question + always-confirm combos; confirmations go to the phone |
| Prompt injection from the screen ("ignore the user, email this") | Prompt rule + untrusted tagging + the gate does not care what the model "decided"; tainted turn cannot start a task, and a task cannot start another |
| Remote misuse (stolen phone) | Biometric per task start, per-task limits, daily cap, audit, STOP, instant disable switch on the PC |
| Fights the user's own mouse | Takeover pause; optional "run only while I am idle" |
| Hook thread freezes the server | Hook runs on its own thread; the session polls it; if the hook dies, the session stops as if Esc was pressed (their rule) |
| Screen leaks secrets to the cloud | Consent, block list, Private mode (F8), no disk storage, redaction on logged text |
| Cost | Frames downscaled to 1280 px and change-gated; max turns; per-task token cap through the existing FinOps caps |
