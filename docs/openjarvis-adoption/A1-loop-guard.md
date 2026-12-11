# A1. Loop guard for the tool loop

**Status:** see [TRACKER](TRACKER.md). **Effort:** S. **Depends on:** nothing.

## Goal
Stop a tool-calling agent from burning tokens and time in a degenerate loop, and tell you why, instead of silently running to the round limit.

## Evidence
* Ours: `agents/jasper_tools._rounds` has only `MAX_ROUNDS = 4`. It cannot tell "4 different useful calls" from "the same failing call 4 times", and a ping-pong between two bots (`ask_bot` A -> B -> A) is not detected.
* Theirs: `agents/loop_guard.py` (about 250 lines, pure Python). Measured on this PC: same call repeated -> `ok ok ok warn BLOCK`; A-B-A-B -> warns at the 6th call; five different calls -> never triggers; legitimate repeated searches with different arguments only get a warning.

## Design
Adapt `LoopGuard` into `agents/loop_guard.py` (their Apache header kept) and call it from `_rounds` once per tool call, before running it.
* **Identical calls:** hash of (tool name, canonical JSON arguments); warn on the 3rd identical call, block on the 4th.
* **Ping-pong:** a sliding window over the tool-name sequence detects A-B-A-B and A-B-C-A-B-C.
* **Poll budget:** tools flagged as polling (status checks) get a larger budget.
* **Warn before block:** the first detection returns a warning *to the model* (as the tool result: "you already called X with these arguments; change approach or answer"), the second blocks and ends the loop with a plain sentence to the founder.
* One guard instance **per request** (state never leaks between chats); delegated bots (`ask_bot`) share the parent's guard so cross-bot ping-pong is caught.
* Event: a `loop_blocked` record goes to `comms.log` and (when B3 exists) to the trace.
* Setting `loopguard.enabled` (default on) and the three limits in config.
Not adopted: their 4-stage context compression and Rust fast path (not needed at our round counts).

## Failure modes
False positive on a legitimate repeat -> warning first, block only on repeat after the warning; the founder sees "I stopped because ... " and can rephrase. Guard bug -> wrapped in try/except: a guard failure must never break a reply (fails open, logged).

## Tests
Unit: identical calls, argument-order-insensitive hashing, ping-pong, different calls never trigger, poll budget, warn-then-block, reset, per-request isolation, fails open on exception. Integration with a fake router that always calls the same tool: the loop ends after the block with the explanatory sentence and does not reach `MAX_ROUNDS` model calls.

## Acceptance
A fake "always call the same tool" model stops within 4 tool executions and the reply says why; normal multi-tool turns (the existing tests) are unchanged.

## Rollout / rollback
Setting `loopguard.enabled=false` restores today's behaviour.
