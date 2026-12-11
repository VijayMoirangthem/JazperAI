# OpenJarvis adoption: plan, designs and tracker

Everything about taking the best ideas from OpenJarvis into Jazper lives in this folder. Start here.

| File | What it is |
|---|---|
| [00-master-plan.md](00-master-plan.md) | Goals, scope, phases, order and dependencies, quality bar, risks, testing strategy |
| [01-decisions.md](01-decisions.md) | The decisions we made and why (including two places where the evidence changed the plan) |
| [TRACKER.md](TRACKER.md) | **Single source of truth for status**: each item's state, commit, tests, what still needs a live check |
| [LIVE-CHECKLIST.md](LIVE-CHECKLIST.md) | Everything that can only be verified on a running PC/phone, in one list, for when resources allow |
| Design docs | One per item, each with goal, evidence, design, privacy, failure modes, tests, acceptance criteria |

Design docs: [A1 loop guard](A1-loop-guard.md) · [A2 checklist judge](A2-checklist-judge.md) · [A3 data-boundary report](A3-data-boundary-report.md) · [A4 SSRF guard](A4-ssrf-guard.md) ·
[B1 local knowledge index](B1-knowledge-index.md) · [B2 standing rules](B2-standing-rules.md) · [B3 traces](B3-traces.md) ·
[C1 skills standard + importer](C1-skills-standard-import.md) · [C2 skill trust tiers](C2-skill-trust-tiers.md) · [C3 phone digest](C3-phone-digest.md) ·
[C4 speech fallback](C4-speech-fallback.md) · [C5 operators](C5-operators.md)

Background: the analysis that produced this plan is [../OPENJARVIS_ANALYSIS.md](../OPENJARVIS_ANALYSIS.md). Their code is at `Project_References/OpenJarvis`.
What we copied or adapted, file by file: [../COPIED_FROM_OPENJARVIS.md](../COPIED_FROM_OPENJARVIS.md).

## Ground rules for every item
1. **Cloud models only. Own ecosystem only** (phone app + this PC over Tailscale; no Telegram/WhatsApp).
2. **Speed first**: nothing may add latency to a chat reply. Background work stays in the background.
3. **Safety first**: Tier-3 actions always need a human; untrusted content never gains permissions; every new automatic action is audit-logged and revocable.
4. **Measure, do not claim**: every item states how it will be verified; "built" and "verified" are different statuses.
5. **Small, tested, reversible steps**: each item ships with unit tests, docs, a tracker update and its own commit.
