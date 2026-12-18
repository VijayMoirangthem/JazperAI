# Copied or adapted from Freefall

Source: `Project_References/freefall` (https://github.com/walidboulanouar/freefall, MIT, copyright the Freefall authors; licence text: `backend/python/hands/LICENSE-FREEFALL`). Per CLAUDE.md we copy freely and keep this short log so a file can be swapped later if Jazper is ever distributed.

| Date | Their file | Our file | How |
|---|---|---|---|
| 2026-12-18 | types.py, clock.py, platforms.py | backend/python/hands/ (same names) | copied unchanged |
| 2026-12-18 | commands.py, draw.py, open_links.py, tlds.py | backend/python/hands/ (same names) | copied unchanged (grammar, ink verbs, open-link rules) |
| 2026-12-18 | act/keys.py, act/events.py, act/mapping.py | backend/python/hands/act/ | copied unchanged |
| 2026-12-18 | tests/test_commands.py | backend/python/tests/test_hands_commands.py | imports renamed; more ported tests follow with the modules they need |
