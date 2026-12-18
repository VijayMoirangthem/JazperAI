# Freefall adoption: "Jazper Hands" (see the screen, use the PC)

Freefall (`Project_References/freefall`, MIT, v0.3.0, 17 Dec 2026) is an open-source voice-and-screen agent: you say what you want, it looks at the screen, and it clicks and types for you. This folder holds the analysis and the plan for building the same ability into Jazper on this Windows PC.

| File | What it is |
|---|---|
| [00-analysis.md](00-analysis.md) | How Freefall works, module by module; what we take, adapt, or leave, and why |
| [01-decisions.md](01-decisions.md) | The decisions (including the ones that need YOUR answer before live use) |
| [02-master-plan.md](02-master-plan.md) | Phases F0-F9: scope, order, design, safety, privacy, tests, acceptance |
| [TRACKER.md](TRACKER.md) | **Status of every phase** (todo / doing / built / verified), commit, tests |
| [LIVE-CHECKLIST.md](LIVE-CHECKLIST.md) | What can only be checked on the running PC and phone |

Copy log (file by file): [../COPIED_FROM_FREEFALL.md](../COPIED_FROM_FREEFALL.md). Freefall's licence text is kept next to the copied code.

## Ground rules (same as the OpenJarvis work, plus three for a feature that can act on the PC)
1. Cloud models only; own ecosystem only (phone app + this PC over Tailscale).
2. Speed first: nothing adds latency to a normal chat reply; the screen is captured **only while a task runs**.
3. Safety first: Tier-3 actions always need a human; untrusted content never gains permissions; everything is audit-logged.
4. Measure, do not claim: `built` and `verified` are different statuses.
5. **Off by default.** Nothing sees the screen or presses a key until you switch "Control my PC" on and approve a task.
6. **You can always stop it**: Esc twice on the PC, a STOP button on the phone, touching the mouse/keyboard pauses it, and the stop does not depend on any model.
7. **The safety rules are code, not model opinion.** The weakest model Freefall measured deleted a file without asking; our gate must stop that whatever model is planning.

## How to turn it on (it is off until you do)
1. Restart Jazper (the launchers now use **Python 3.12** from `backend/.venv312` when it exists, F-D26). `python -m hands.doctor` must say the regex self-test is ok.
2. Desktop app > **Control my PC**: follow the checklist at the top. Switch the feature on, pick a model from the list and press **Test** (made-up window, none of your screen), press **Use**, tick the consent line for that provider. The checklist turns green when every step is done.
3. Ask for a task there, in chat ("use my PC to ..."), or on the phone (Settings > Control my PC). Approve the card. Stop: Esc twice, Stop button, or touch the mouse/keyboard.
4. Check without any model or network: `python -m hands.doctor` (what it can see) and `python -m hands.smoke` (a whole run on the real screen with nothing injected).

## Where things are
`backend/python/hands/` (copied Freefall core + our `session.py`, `service.py`, `provider.py`, `decider.py`, `selftest.py`, `winfocus.py`, `act/opener.py`), `api/routes/hands.py` (`/api/hands/*`), phone routes in `api/routes/remote.py` (`/remote/v1/hands*`), Jasper tools `computer`, `computer_status`, `computer_stop`, settings in `storage/hands/settings.json`, run logs in `storage/hands/runs/` (typed text, no pictures), phone screen `mobile/app/control-pc.tsx`, desktop panel `app/src/components/panels/HandsPanel.tsx`.

## Limits you should know
- Windows does not let a normal program send keys or clicks to windows running **as administrator** (UAC prompts, an elevated terminal). Hands cannot control those and will not try.
- The screen picture goes to the one provider you consented to, for the length of an approved task. Jazper cannot pick a paid model for you and never ticks the consent for you.
- Typed text is checked by the gate before it is sent; a Return in a text box (which may send) and any risky line still ask you.
