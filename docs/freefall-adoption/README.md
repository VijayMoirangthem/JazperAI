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
