# Tracker: OpenJarvis adoption

Status: `todo` -> `doing` -> `built` (code + unit tests) -> `verified` (checked live). Updated with every commit; the commit hash is the proof.
Branch `claude/resource-aware-agents`. Nothing is merged or deployed.

| # | Item | Design | Status | Commit | Tests | Live check still needed |
|---|---|---|---|---|---|---|
| A1 | Loop guard in the tool loop | [A1](A1-loop-guard.md) | built | 8605a74 | 11 new; 51 neighbours pass | real tool loop on a stuck prompt |
| A4 | SSRF guard for URL-fetching code | [A4](A4-ssrf-guard.md) | built | 38577cb | 40 new; 18 neighbours pass | |
| A3 | Data-boundary report ("what leaves this PC") | [A3](A3-data-boundary-report.md) | built | a073299 | 9 backend + 3 mobile new; typecheck clean | view on phone/desktop |
| A2 | Checklist judge for the quality test set | [A2](A2-checklist-judge.md) | built | c382823 | 13 new; evalset 21 pass | first judged run |
| B3 | Traces + analyser | [B3](B3-traces.md) | built | e119645 | 16 new | real chat writes traces |
| B1 | Local knowledge index (Gmail, Drive, Calendar) | [B1](B1-knowledge-index.md) | built | e119645 | 57 new (31 store/search/sync + 26 wiring); full non-db suite 719 passed before B1 | real backfill, counts vs Gmail, memory use |
| B2 | Standing rules (scoped Tier-3 permissions) | [B2](B2-standing-rules.md) | built | (this commit) | 49 backend + 10 mobile new; full non-db backend suite 825 passed; mobile 351 passed, tsc clean | create/use/revoke from the phone |
| C3 | Phone digest (existing briefing, phone delivery) | [C3](C3-phone-digest.md) | built | (next commit) | 16 backend + 4 mobile new; mobile 351 passed, tsc clean | notification + audio on the phone |
| C1 | SKILL.md standard + Hermes importer | [C1](C1-skills-standard-import.md) | built | (this commit) | 46 new (shared with C2); Hermes tree: 58/58 files parse | run migration 0022, dry-run, import two, review one, use it |
| C2 | Skill trust tiers + capability list | [C2](C2-skill-trust-tiers.md) | built | (this commit) | scanner, trust rules, review flow covered by the same 46 | import a skill that mentions sending mail: refused until reviewed |
| C4 | Speech back-end registry with fallback | [C4](C4-speech-fallback.md) | built | (this commit) | 19 new; voice2 + data-boundary + stt neighbours pass (37 total) | simulate Edge TTS outage |
| C5 | Declarative operators for scheduled bots | [C5](C5-operators.md) | built | (this commit) | 29 backend + 2 mobile new; mobile 353 passed, tsc clean | enable one operator; run at schedule; state survives restart |

Build order and reasons: [00-master-plan.md](00-master-plan.md#3-order-and-dependencies). Live checks are collected in [LIVE-CHECKLIST.md](LIVE-CHECKLIST.md).

**2026-12-12:** all 12 items are `built`; none is `verified` yet. Full non-db backend suite: 934 passed, 1 skipped (100 db/integration tests need Postgres and were not run). Mobile: 353 passed, tsc clean. Commits are on `claude/resource-aware-agents`, not merged, not pushed after e119645.
