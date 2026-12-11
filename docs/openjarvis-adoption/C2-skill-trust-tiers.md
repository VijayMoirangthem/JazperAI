# C2. Skill trust tiers + capability list

**Effort:** M. **Depends on:** nothing. **Must be built before** [C1](C1-skills-standard-import.md) import is enabled.

## Goal
A skill is text that steers an agent that can act (send mail, edit files). Anything that did not come from us must be treated as untrusted instructions: unreviewed skills cannot gain dangerous capabilities, and you always see where a skill came from.

## Evidence
* Ours: all skills are equal; bots can create/patch them; the tool loop gates dangerous *tools*, but a skill body could still push a bot toward them or carry injected instructions.
* Theirs: `skills/security.py`: trust tiers `bundled > workspace > indexed > unreviewed`, a capability list per skill (`shell:execute`, `network:listen`, `filesystem:write` are "dangerous"), and validation of required capabilities against an allowed set.

## Design
* Columns added to `shared.skills` by a migration: `source text`, `trust_tier text default 'own'`, `capabilities jsonb default '[]'`, `content_hash text`, `reviewed_at timestamptz`, `reviewed_by text`. Tiers: **own** (written by Jazper's bots or you), **imported_vetted** (Hermes set, after review), **unreviewed** (anything imported).
* Capabilities map onto our tools: `mail.send`, `files.write`, `files.share`, `shell`, `network`, `connector.use`, `delegate`. A skill declares what it needs (or a scanner infers it from the body: mentions of `send_email`, `fs_write`, `curl`, `rm`, etc.).
* **Rules:** an unreviewed skill is *disabled by default*; when enabled it may only be used by a bot whose own allowlist already includes every capability it declares; dangerous capabilities (`mail.send`, `files.share`, `shell`, `network`) need an explicit review action by you.
* **Scanner** (`agents/skill_scan.py`): flags prompt-injection patterns ("ignore previous instructions", "do not tell the user", "send ... to ..."), embedded URLs, base64 blobs, commands that delete/overwrite/exfiltrate, and hidden Unicode; result stored with the skill and shown in the review screen. Scanner results can only *raise* risk, never lower it.
* **Review flow:** desktop Skills panel and phone screen show tier, source, capabilities, scan flags and the body; actions: Approve (sets reviewed + enables), Reject (deletes), Edit then approve (becomes `own`).
* Catalog shows a tier marker; the tool loop refuses `view_skill` for a disabled or capability-exceeding skill with a clear reason.
* Audit entry on every import, review and enable.

## Failure modes
Scanner false negative -> the tier rules, not the scanner, are the safety: unreviewed means no dangerous capability regardless of scan results. Migration failure -> import stays disabled (feature flag checks the columns exist).

## Tests
Tier assignment; capability inference from sample bodies; scanner on injection/exfiltration/hidden-Unicode samples and clean samples; enable/use refused for unreviewed + dangerous; allowed for own; review transitions; audit written; migration flag check; the catalog marker.

## Live checks
Import one skill that mentions sending mail: it must show as dangerous and refuse to run until you review it.
