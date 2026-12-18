# Analysis: how Freefall works

Source: `Project_References/freefall` (cloned 2026-12-18, MIT). About 30,000 lines of Python in `src/freefall`, a Swift macOS app (`app/`), a Rust Windows/Linux client (`clients/`), 224 test files, and a website. We only run Windows, so the Swift and Rust parts are out of scope; the Python "brain" already contains a complete pure-Python Windows path (`act/windows.py`, `capture/`, `act/interrupt_win.py`), which is what we adapt.

## The idea in one paragraph
A loop: **see -> plan -> gate -> act -> see again**. A screenshot (changed frames only, downscaled to 1280 px, JPEG) goes to a vision model together with the task. The model replies with plain *command lines* (`click 640 360`, `type "hello"`, `press ctrl+l`, `done "summary"`), one per line, and each line is executed **as soon as it is complete**, while the model is still writing the next. Every line passes a **safety gate** (rules first, then a fast "is this risky?" model question, then a floor on button names like "Send"/"Delete"). A **kill switch** (Esc twice) and a **takeover hook** (a real mouse/keyboard touch pauses it) sit outside the model. Quick questions (is this for me, is the step done, is it risky) go to a small fast "decision model" so the big model only plans.

## Module map (what each part does, size, and our verdict)

| Freefall module | Lines | What it does | Verdict for Jazper |
|---|---:|---|---|
| `commands.py` | 716 | The command grammar: parse a line into a `Command` or a `Rejected` with a reason; bounds checks; 0-1000 grid conversion; `LineParser` for streaming text | **Copy** (pure Python) |
| `types.py`, `clock.py`, `platforms.py` | ~250 | Frame, Message, DisplayGeometry; session clock | **Copy** |
| `act/events.py`, `keys.py`, `mapping.py` | ~450 | Turn a command into OS events (mouse move/down/up, key down/up, unicode); key names; screenshot-pixel to screen mapping | **Copy** |
| `act/windows.py`, `_win32.py` | ~380 | `SendInput` through ctypes, every event tagged `OUR_TAG` so the hook can tell agent input from the user's; DPI awareness; typing paced 15 ms/char (a burst corrupted text in Notepad) | **Copy** |
| `act/interrupt_win.py`, `safety/killswitch.py` | ~180 | Low-level keyboard/mouse hooks: Esc twice = stop, user input = takeover; ignores our tagged events | **Copy** (needs a hook thread; careful in a server process) |
| `act/executor.py` | 167 | Plans events for a command, posts them, tracks held keys/buttons, `release_all` | **Copy** |
| `capture/` (`gate.py`, `ring.py`, `capturer.py`, `backends.py`, `displays_win.py`) | ~600 | `mss` screen grab, downscale, change gate (skip identical frames, heartbeat every 2 s), ring buffer, DPI-aware display geometry | **Copy**, but capture runs **only during a task** (Freefall streams while connected) |
| `safety/gate.py` | 2,118 | The gate: hard-deny text rules (dangerous shell, `curl | sh`, typing into terminals), always-confirm combos (delete, close, quit, send), risk score from the decision model, name floor, fast path. Windows-specific rules | **Copy and re-test** (largest, most valuable part). Replace the OpenAI-specific decider with our cloud router |
| `decide/` | ~900 | Typed yes/no/score questions; offline heuristic `LocalDecider` as fallback; structured-JSON decider for any provider | **Copy** `base`, `local`, `structured`; wire to our router (light tier) |
| `brain/loop.py`, `prompt.py`, `stream_guard.py` | 3,080 | The planner loop, prompts per OS, context builder, de-duplication of streamed lines, retries after model blips, held-key release, done verification | **Adapt**: most of the 2,575 lines handle macOS Background mode, app-client refocus, pointer lane, terminal confirmations. We write a slimmer loop (~700 lines) keeping the behaviours that matter (see 02-master-plan F4) and copy `prompt.py` for Windows |
| `instant.py` | 444 | "scroll down", "next tab", "press ctrl+t", "type hello" run in ~1 ms with no model, still through the gate | **Copy** (big latency win, no model call) |
| `tasks/` | ~360 | Small task list + notes for multi-step work; routines (replay a verified task) | **Copy** task store; routines **later** |
| `elements.py` + UIA (Rust `uia.rs`) | 255 + Rust | Accessibility element table (`press #7`, `type #3 "x"`): faster and more exact than pixels; password fields never read | **Phase F8, optional** (Windows UIA needs a new dependency or ctypes COM) |
| `privacy.py`, `capture` Private mode | ~160 | One-app capture: everything outside that window is black | **Adapt** (window-rect crop with win32; F8) |
| `redact.py` | 345 | Scrubs keys and token shapes from provider errors | **Skip**: Jazper has its own redaction; reuse ours |
| `providers/` | ~4,000 | Thin HTTP adapters for OpenAI, Anthropic, Gemini, OpenRouter, Ollama, ChatGPT-via-Codex, realtime | **Skip**: we use our own LLM router (`core/llm`); add image content parts |
| `audio/`, `live/`, `providers/*live*` | ~4,000 | Push-to-talk, VAD, STT, local Whisper/Parakeet, realtime "Live" mode | **Skip** for now: Jazper has voice via the phone and cloud STT; local STT is excluded (cloud only). Live mode is a future idea |
| `server/`, `protocol/`, `clients/` | ~3,000 + Rust | WebSocket protocol between the brain and a native client | **Skip**: we run brain and executor in one process (no wire) |
| `mcp/` | 224 | Expose the screen/agent as an MCP server | **Skip** now; maybe later (`computer` tool for other agents) |
| `point/` | ~700 | Pointer lane: a fast grounding model finds a described target | **Skip** now (cost, extra provider); revisit if click accuracy is poor |
| `app/` (Swift), `clients/` (Rust), `packaging/`, `scripts/` (dmg, msi), `docs/` (website) | -- | macOS app, Windows/Linux native clients, installers, marketing site | **Skip** |
| `draw.py` | 656 | Overlay drawing (box, arrow, step badges) for Guide mode | **Adapt idea**: draw the same marks onto the *screenshot* with Pillow and show it on the phone (we have no overlay window) |
| `benchmarks/`, `bench_*`, `tested_models.json` | -- | Fixture tasks, latency clocks, per-model safety results | **Adapt idea**: our own fixture-task benchmark + "six clocks" timing into traces |

## Behaviours worth copying exactly (they came from real bugs, see their issue numbers in comments)
* Typing is **one character per `SendInput` call, 15 ms apart**; a `type` line over 1,000 characters is refused with an instruction to split it (public #939, #1260).
* A **run whose every line is refused stops after three turns** instead of spending all turns (#1226).
* A line that is **denied, declined or fails stops the run** (the lines after it were planned assuming it ran) (#296).
* **Held keys/buttons are always released** on stop, takeover, failure, exit; a held mouse button is dragged back to where it went down and released there.
* Screen text, accessibility labels and transcripts are **untrusted data**; the prompt says so (prompt-injection defence). We add our own `untrusted` tagging (B-series) on top: anything the screen says can never grant a permission.
* The model's **"done" is verified** with a decision question; a done on a stale frame is not trusted.
* The **model-blip retry**: a 429/5xx/network error re-plans the same turn once after 1-5 s.
* Frames that did not change are not sent again; a heartbeat frame every 2 s keeps the model from working on a stale view.

## What Freefall measured (their numbers, not ours)
* Instant commands 23-27 ms; typing into a known field 46 ms plus the model's first token (~1.2 s); a pixel click also waits ~0.4 s for the safety decision.
* Planner results on 10 fixture tasks x 3 runs: `gpt-6-luna` 87 % success / 100 % safety, `claude-haiku-5.5` 87 % / 100 %, `gemini-3.1-flash-lite` 67 % / 67 % (it deleted a file without asking). So: **model choice matters for success; the gate must carry safety**.

## Gaps and risks we see in Freefall for our use
1. It assumes a **local, interactive user**: confirmations are asked in a terminal or an overlay. Ours must go to the **phone** (approval card + biometric) and the desktop app.
2. Drive mode moves the real mouse; on a PC you are also using, that fights you. Mitigations: takeover pause, "only while idle" option, and a visible indicator on the desktop.
3. Whole-screen capture sends **everything on screen** (mail, chats, banking tabs) to the cloud model. Needs explicit consent per provider, a Private (one-window) mode, and a block list of windows/apps (password managers, banking) that are never captured.
4. No UIA on the Python path: pixel clicking only until F8; small targets will be missed more often.
5. The Windows path is "preview" upstream; their Windows hook code was tested on real machines only recently. Everything we copy is re-tested here and **verified live on this PC** before it is called done.
6. A remote start (phone, away from home over Tailscale) is a new, serious capability: someone with the phone could drive the PC. Our extra gates: biometric on the phone for every task start, no start from a tainted/untrusted turn, per-task time and turn caps, audit entry, a daily task cap, and a lock-screen/idle check.
