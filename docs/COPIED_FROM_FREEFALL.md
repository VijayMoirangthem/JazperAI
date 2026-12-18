# Copied or adapted from Freefall

Source: `Project_References/freefall` (https://github.com/walidboulanouar/freefall, MIT, copyright the Freefall authors; licence text: `backend/python/hands/LICENSE-FREEFALL`). Per CLAUDE.md we copy freely and keep this short log so a file can be swapped later if Jazper is ever distributed.

| Date | Their file | Our file | How |
|---|---|---|---|
| 2026-12-18 | types.py, clock.py, platforms.py | backend/python/hands/ (same names) | copied unchanged |
| 2026-12-18 | commands.py, draw.py, open_links.py, tlds.py | backend/python/hands/ (same names) | copied unchanged (grammar, ink verbs, open-link rules) |
| 2026-12-18 | act/keys.py, act/events.py, act/mapping.py | backend/python/hands/act/ | copied unchanged |
| 2026-12-18 | tests/test_commands.py | backend/python/tests/test_hands_commands.py | imports renamed; more ported tests follow with the modules they need |
| 2026-12-18 | capture/ (gate, ring, capturer, backends, displays, displays_win) | backend/python/hands/capture/ | copied unchanged |
| 2026-12-18 | _win32.py, act/windows.py, act/executor.py, act/interrupt.py, act/interrupt_win.py, act/quartz.py, act/backend.py, safety/killswitch.py, elements.py | backend/python/hands/ (same paths) | copied unchanged |
| 2026-12-18 | tests: test_mss_capture, test_windows_input, test_windows_hook, test_windows_display | backend/python/tests/test_hands_*.py | imports renamed; 4 tests skipped until the loop (F4) exists |
| 2026-12-18 | (idea) sensitive-window handling | backend/python/hands/winfocus.py, doctor.py | ours: foreground window reader and never-capture list (F-D10) |
| 2026-12-18 | safety/{gate,terminal,acting}.py, decide/*, providers/{base,fake}.py, redact.py, tasks/*, brain/{loop,prompt,stream_guard}.py, console.py, telemetry.py, datadir.py, app_notes.py, instant.py, act/{focus,ax}.py | backend/python/hands/ (same paths) | copied; decide/__init__ and providers/__init__ minimal |
| 2026-12-18 | (ours) provider.py, decider.py, selftest.py, config.py | backend/python/hands/ | router-backed vision provider, cloud decider, regex-engine self-test, key-env list |
| 2026-12-18 | ~70 Freefall tests + gate parity fixtures | backend/python/tests/test_hands_*.py, hands_fixtures/ | imports renamed; engine-dependent ones skip unless selftest.ok(); server-bound ones dropped |
| 2026-12-18 | (ours) session.py, service.py, smoke.py, act/opener.py, api/routes/hands.py, mobile control-pc screen, HandsPanel | backend/python/hands/, api/, mobile/, app/ | new code for Jazper: run wrapper, rules, routes, UI. `brain/prompt.py` got a Windows `open` line; `act/executor.py` got an `opener` hook |
| 2026-12-18 | (ours) act/uia.py | backend/python/hands/act/ | Windows focus reader for the gate (Freefall's Windows app does this in its own client) |
