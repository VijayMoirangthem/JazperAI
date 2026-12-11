# Master plan

## 1. Goal
Make Jazper faster, safer and more capable by adopting what OpenJarvis does better, **without** its local-model stack, its messenger channels, or any dependency on its package.
Success = Jazper answers mail/file questions in milliseconds from a local index; a stuck tool loop can no longer burn tokens; you can see what leaves the PC;
quality and speed are scored the same way every night; and a morning briefing arrives on the phone, spoken in your language.

## 2. Scope
In: items A1-A4, B1-B3, C1-C5 (see the design docs). Out: local engines, hardware/energy accounting, 32 messenger channels, Pearl mining, Apple-only connectors, their telemetry,
DSPy/GEPA optimisation and spec search (need months of trace data first; revisit after B3 has collected some).

## 3. Order and dependencies
```
A1 loop guard ─────────────┐
A4 SSRF guard              │ independent, small, start here
A3 data-boundary report    │
A2 checklist judge ────────┘
B3 traces  ──────────────────────────► (feeds A2 nightly comparison, later learned routing)
B1 local knowledge index ───────────► C3 phone digest (uses the index)  ──► C5 operators (digest becomes the first operator)
B2 standing rules (independent; needs the phone approvals screen)
C1 skills standard + importer ──► C2 skill trust tiers  (C2 is built BEFORE any import is enabled)
C4 speech fallback (independent)
```
Build order: **A1, A4, A3, A2, B3, B1, B2, C3, C1, C2, C4, C5.** Reason: the small safety/measurement items first (they protect and measure everything after);
B1 is the largest and most valuable, so it gets the most attention once the measurement tools exist; C2 before C1's import is switched on.

## 4. Quality bar (definition of done for an item)
- [ ] Design doc exists and matches what was built (update it if reality differed).
- [ ] Unit tests for the logic, written with fakes so they run with no database, network, phone or model.
- [ ] Failure modes tested (provider down, bad data, empty input, hostile input where relevant).
- [ ] No new local model; no new third-party messenger; no secret in logs or API answers (redaction tests where text is stored or returned).
- [ ] Route snapshot, secrets manifest and docs updated when endpoints/settings change.
- [ ] Full non-database backend suite and the mobile suite still pass.
- [ ] Tracker updated with the commit hash and an honest list of what still needs a live check (added to LIVE-CHECKLIST.md).
- [ ] Status is `built` until it has been checked live; only then `verified`.

## 5. Testing strategy (the PC has little free RAM and Postgres/Docker are often down)
- **Prefer storage that needs no server**: the knowledge index, traces and standing rules use SQLite files under `storage/`, so their tests run anywhere and the features work even when Docker is off.
- Network/cloud/Google/Android code is tested against **fake servers and fake clients** (the pattern already used for the speech, embeddings and Gmail tests).
- Performance claims get a test with a generous threshold plus a measurement recorded in the doc.
- Everything that truly needs the real world goes to LIVE-CHECKLIST.md.

## 6. Risk register
| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Local mail index holds a copy of private mail | certain | medium | exclusions (labels/senders/folders), retention limit, one-tap wipe, file kept out of git and backups unless you opt in, clear statement that it relies on disk encryption (BitLocker) |
| Index goes stale or disagrees with Gmail | likely | medium | sync every 10 min, show "indexed N min ago", live fallback for "latest/unread", periodic reconcile |
| Loop guard blocks a legitimate repeat | possible | low | warn first, then block; limits configurable; blocks are visible in the reply and in traces |
| A standing rule is abused (stolen phone, injected content) | low | high | Tier-3 allowlist is tiny; hard denylist (money, filings, deploy, secrets, merges); created only with biometric; expiry and daily cap; **never applies to turns that touched untrusted content**; every use audit-logged and notified |
| Imported skill carries a prompt injection or a dangerous command | likely (community skills) | high | C2 trust tiers first; imported = unreviewed; no dangerous capability without approval; start with the vetted Hermes set only |
| Judge model is fooled by the answer it is scoring | possible | low | answer wrapped as data, judge told to ignore instructions inside it, keyword checks stay as the first pass |
| Adding features slows chat | possible | high | nothing synchronous in the reply path except a millisecond-scale index lookup; trace writes are fire-and-forget; latency checked by the nightly run |
| Work cannot be verified live for a long time | certain for now | medium | `built` vs `verified` status, LIVE-CHECKLIST.md, unit tests with fakes |
| Scope creep | likely | medium | the "Out" list above; new ideas go to the end of the tracker |

## 7. Rollout and rollback
Every new behaviour sits behind a setting with a safe default (`knowledge.enabled`, `loopguard.enabled`, `standing_rules.enabled`, `digest.enabled`...). Rollback = switch it off; data files under `storage/` can be deleted without harming the rest of Jazper.

## 8. Resource use
No item adds a resident model or a heavy process. The index is a file plus a 10-minute background sync; traces are a small file; the nightly run already skips itself when the PC is busy.
