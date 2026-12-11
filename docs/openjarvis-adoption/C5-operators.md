# C5. Declarative operators for scheduled bots

**Effort:** M. **Priority:** low. **Depends on:** B3 (to record runs), C3 (the digest is the first operator).

## Goal
Add or change a scheduled helper ("morning digest", "system watcher", "knowledge curator") by editing a small TOML file instead of writing Python, with its own saved state between runs and visible run history.

## Evidence
* Ours: scheduled jobs are Python functions registered in `main.py`/`core/scheduler` (briefings, Google keep-alive, self-check, nightly run, workers). Each new job is a code change and has no common state/history model.
* Theirs: `operators/` + `operators/data/*.toml`: id, name, schedule (interval or cron), agent (tools, max turns, temperature, system prompt with phases) and a persisted state key; an `OperatorManager` reconciles TOML files with the scheduler.

## Design
* `operators/spec.py`: strict TOML schema (`id`, `name`, `enabled`, `schedule` interval|cron, `agent.bot` slug **or** `agent.tools` allowlist, `agent.prompt`, `max_turns`, `timeout_s`, `deliver` = none|phone|digest, `state_keys`), validation, size limits.
* `operators/runner.py`: runs one tick through the existing bot tool loop (`jasper_tools.run_bot`) so every operator inherits tool allowlists, approvals, the loop guard (A1) and traces (B3); state is loaded before and saved after into `storage/state/operators.db`.
* `operators/manager.py`: scans `config/operators/*.toml`, registers/unregisters APScheduler jobs, re-reads on change, per-operator rate limit and a failure counter that auto-pauses after 3 consecutive failures (with a phone alert via the self-check path).
* Safety: an operator can only use tools its bot is allowed; Tier-3 actions inside an operator still need approval (the approval card names the operator); operators cannot create other operators.
* Shipped examples: `digest.toml` (C3), `system-watch.toml`, `knowledge-curator.toml` (reports index health). Phone: list of operators with last run, status, Pause.

## Failure modes
Bad TOML -> that file rejected with a reason, others unaffected. Runaway operator -> turn/time limits + auto-pause. State corruption -> reset that operator's state, keep history.

## Tests
Schema validation (good/bad/hostile), schedule registration with a fake scheduler, tick with fake tool loop, state persistence across ticks, auto-pause after 3 failures, rate limit, disabled operators not scheduled, config reload.

## Live checks
Enable one operator; its run appears at the scheduled time; state survives a restart.
