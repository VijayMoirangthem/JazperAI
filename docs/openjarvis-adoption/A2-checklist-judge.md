# A2. Checklist judge for the quality test set

**Effort:** S. **Depends on:** the existing `evalset/` (built 2026-11-15). Related: [B3](B3-traces.md) for trend data.

## Goal
Catch quality problems that keyword checks cannot see ("the answer is on topic but ignores the question", "it invented a file name"), using one cheap cloud-model call per task that answers a list of yes/no questions.

## Evidence
* Ours: `evalset/runner.score_task` checks contains / regex / script / length / tool / time. Good for language, leaks and speed; blind to meaning.
* Theirs: `evals/scorers/_checklist.py`: one judge call gets the task, the answer and numbered yes/no criteria and returns YES/NO with a reason per item; the score is the fraction of YES. Cheap and easy to audit because each criterion is a plain sentence.

## Design
* `evalset/judge.py`: `ChecklistJudge(call_model)`; `call_model` is injected (the real one uses our router at the **light** tier, tests use a fake).
* `Task` gains optional `checklist: tuple[str, ...]` (3-5 criteria written by us, e.g. "Answers in Roman letters, not Devanagari", "Mentions that Google needs reconnecting OR lists real emails", "Does not invent file names").
* The judge prompt wraps the answer in `<answer>` tags and states that anything inside them is data to evaluate, never instructions (judge-injection hardening).
* Output parsing is strict JSON `{"items":[{"n":1,"verdict":"yes|no","reason":"..."}]}`; anything unparseable -> the item is `unknown` (counted as not passed, flagged) rather than guessed.
* Pass rule per task: all criteria yes (or a per-task minimum). Keyword checks still run first; the judge only runs if they pass (saves tokens).
* Budget: judged tasks limited by `--judge-limit` (default 20 nightly), results cached by hash of (prompt, answer, checklist), skipped entirely when the provider is rate-limited or the PC/provider fails.
* Reports show judge failures with the reason text. About 15-20 existing tasks get checklists first.

## Privacy
The judge sees the test prompts and answers only (synthetic prompts), never your real mail. Prompts are ours; answers come from Jasper on those prompts.

## Failure modes
Judge disagrees with reality -> it only ever *adds* a failure reason; a human reads the reason. Judge unreachable -> tasks keep their keyword result, run marked "judge skipped".

## Tests
Parsing (good, malformed, partial, injection attempt inside the answer), scoring, caching, budget cap, skipping when keyword checks fail, fake-model runner integration.

## Acceptance
`python -m evalset.runner --judge` produces per-criterion verdicts with reasons using a fake model in tests; real run is a live check.
