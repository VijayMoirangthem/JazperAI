# B3. Traces + analyser

**Effort:** M. **Depends on:** nothing. **Feeds:** [A2](A2-checklist-judge.md) trend data, later learned routing.

## Goal
Know, with numbers, what each chat turn actually did: which route (fast path, plain, tool loop), which tools, which model, how long, whether it fell back or failed, in which language. Then answer "is plain-chat fast and correct?", "which tool fails most?", "did yesterday's change make Hinglish slower?" from data instead of guesses.

## Evidence
* Ours: `comms.log` has free-text events; the nightly run measures 60 synthetic tasks; `finops` records tokens/cost per call. There is no per-turn record joining route, tools, latency and outcome.
* Theirs: `traces/` (`TraceStore`, `TraceCollector`, `TraceAnalyzer`): every interaction becomes a trace of steps; the analyser groups by (model, agent), by tool and by query class.

## Design
SQLite `storage/state/traces.db`, table `turns`:
`id, ts, channel (phone|desktop|remote|eval), slug, route (fast|plain|plain_fallback|tool|error), lang (english|hinglish|hindi), model, tier, tokens_in, tokens_out, first_event_s, first_text_s, total_s, tools (json list), tool_errors, loop_blocked, memory_used, user_chars, reply_chars, error (short code)`.
**No message text is stored** (lengths only): a trace store with content would be a second copy of your conversations (decision D7). An opt-in `traces.keep_text` exists for debugging, off by default, auto-expiring after 7 days.
* Writer: `core/traces.py` `record(turn)`, called from `chat2` in a `finally` via `asyncio.create_task` (fire-and-forget, errors swallowed and counted): **zero added latency** to a reply.
* Context collection: a per-request `TurnTrace` object (contextvar) that `chat2`, `chatmode`, `jasper_tools` and the loop guard add facts to (route chosen, tools run, fallback taken, loop block).
* Analyser: `summary(days)` -> counts by route and language, p50/p95 of `first_text_s` and `total_s`, plain->tool fallback rate, top failing tools, loop blocks, error codes, hourly latency; `compare(window_a, window_b)` for before/after a change.
* Retention: 90 days (setting), vacuum weekly.
API: `GET /api/system/traces/summary?days=7`; phone: summary tile on the System health screen. The nightly run (A2) includes the summary delta.

## Failure modes
Disk/DB error -> counted, never raised. Clock changes -> ordering by id. Contextvar missing (background tasks) -> no trace, not an error.

## Tests
Store/record/summary maths; percentiles; grouping; retention; no-text guarantee (scan every column for the prompt/reply strings in a test); fire-and-forget does not delay the stream (timing test with a slow writer); contextvar isolation between concurrent requests; `chat2` integration with the fake router (fast, plain, plain_fallback, tool, error routes each recorded correctly).

## Acceptance
Each route in the existing chat tests produces exactly one correct trace row, with no text, and reply latency is unchanged.

## Live checks
A few real chats show up with plausible routes and times.
