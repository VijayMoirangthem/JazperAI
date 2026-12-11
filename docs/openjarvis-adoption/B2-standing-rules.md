# B2. Standing rules (scoped Tier-3 permissions)

**Effort:** M. **Depends on:** the phone approvals screen (exists). **Replaces** the original "remembered approvals" idea: see decision [D4](01-decisions.md#d4-b2-is-redesigned-standing-rules-not-remembered-approvals-the-evidence-changed-the-plan).

## Goal
Fewer phone prompts for the few Tier-3 actions you do repeatedly (for example "send an email to Kunal"), **without** weakening the rule that dangerous actions need a human.

## Evidence
* Ours: `core/hitl.gate`: Tier 1 automatic; Tier 2 proceeds after a 5 s veto window (or automatically at higher autonomy levels); **Tier 3 always waits for explicit approval**. So the prompt fatigue is in Tier 3, and remembering Tier-2 decisions would change nothing.
* Theirs: `tools/approval_store.py`: remembered decisions keyed by `action:fingerprint` with tiers (trivial / low / medium / high). We take the *fingerprint idea*, not the "remember anything" behaviour.

## Design
**What a rule is:** `{id, action, fingerprint, description, created_at, expires_at, daily_cap, uses_today, last_used, revoked}` stored in `storage/state/standing_rules.db` (SQLite).
**Eligible actions (allowlist, tiny):** `email.send_external` with fingerprint `to:<exact address>`; `file.share` with fingerprint `to:<exact address>` and role reader only.
**Never eligible (hard denylist in code, not config):** `payment.authorize`, `filing.submit`, `deploy.production`, `secrets.export`, `git.merge_main`, `linkedin.apply`, any trash/delete, any bulk action, anything whose recipient is not an exact address (no wildcards/domains).
**Creating one:** only from an approval card on the phone: after you approve an eligible action with your fingerprint, the card offers "Allow this kind for 30 days (max 5 a day)". Creating needs the same biometric confirmation; expiry 30 days default, 90 max; cap default 5/day.
**Using one:** `hitl.gate(..., facts={"recipient": ...})` looks for a matching, unexpired, under-cap, un-revoked rule **only if the turn is not tainted** (no untrusted content: email bodies, web pages, attachments touched this turn). If it matches, the action proceeds; the use is written to the hash-chained audit log and a notice appears on the phone ("Sent to kunal@... without asking: standing rule #3"). Any mismatch (different address, expired, cap reached, tainted turn, denylisted action) -> the normal Tier-3 approval.
**Managing:** phone screen "Standing rules" lists rules with uses and expiry and a Revoke button; revoking is immediate and needs no biometric (reducing permission is always safe).

## Why this is safe enough
Tiny allowlist; exact-address match; short life; daily cap; biometric to create; never during tainted turns (blocks "an email told Jasper to email someone"); every use audited and visible; revocable at once. A stolen unlocked phone can create at most a rule for an address it also needs the fingerprint to approve.

## Failure modes
Rule store unreadable -> no rules apply (fail closed to normal approval). Clock skew -> expiry compares with the PC clock only. Race on the daily cap -> counted in one SQLite transaction.

## Tests
Matching (exact address only; case-insensitive; no domain wildcard), expiry, cap and daily reset, revoke, denylist (every denylisted action refused even if a rule row is forged), tainted turn bypass, audit record written, notice emitted, creation requires confirm, corrupt store fails closed, `gate()` integration with fakes (Tier 3 with rule proceeds; without rule still waits), API handlers.

## Acceptance
With a rule, a matching send proceeds and is audited; every other Tier-3 path is unchanged; revocation takes effect on the next call.

## Live checks
Create from a real approval with fingerprint, use it, see the notice, revoke, confirm the next send asks again.
