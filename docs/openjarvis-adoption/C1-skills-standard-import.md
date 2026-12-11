# C1. SKILL.md standard + Hermes importer

**Effort:** M. **Depends on:** [C2](C2-skill-trust-tiers.md) must be built first (import stays **disabled** until trust tiers exist).

## Goal
Let Jazper reuse well-made, community-reviewed skills (starting with the Hermes set we already have in `Project_References/hermes-agent`) by speaking the open SKILL.md format, while keeping our own self-learning skills.

## Evidence
* Ours: `shared.skills(name, description, body, owner, version, uses, wins, losses, created_by, enabled, ...)`. Skills are short numbered procedures written by bots (`review_turn` creates/patches them from real exchanges) with use/win/loss tracking and history. No import, no standard format, no declared capabilities.
* Theirs: skills follow the open agentskills.io format (`SKILL.md` with frontmatter `name`, `description`, optional vendor fields), a two-pass parser (strict, then tolerant with a field-mapping table), source resolvers (Hermes, OpenClaw, any GitHub repo), a lightweight catalog injected into the prompt, and the full body loaded only when a skill is chosen.

## Design
* `agents/skill_format.py`: `parse_skill_md(text) -> SkillDoc` (name, description, body, tags, required_capabilities, source metadata); strict validation (name kebab-case <= 60, description <= 300), tolerant mapping of vendor fields; unknown fields preserved in `metadata`, never executed.
* `agents/skill_import.py`: `HermesResolver` reads a local directory tree `skills/<category>/<skill>/SKILL.md`; `import_skill(doc, trust)` calls the existing `skills.save` with `created_by="import:hermes"`, `enabled=False` until reviewed (see C2), and records source path + content hash for updates.
* **Dry run first:** `scripts/skills_import.py --source Project_References/hermes-agent --dry-run` prints what would be imported, with each skill's capability list and risk flags; `--apply` writes. No network access needed (local clone).
* Export: `skills.export(name)` -> SKILL.md so our own learned skills can be shared or backed up.
* The prompt keeps using the compact catalog; imported skills appear only when enabled and are marked in the catalog by trust tier (C2).
* Body size cap (6,000) respected: long skills are stored with a pointer note, never truncated silently.

## Not in scope
OpenClaw (about 13,700 community skills) and arbitrary GitHub repos: left unimplemented until C2 plus a review process exist (decision D10).

## Failure modes
Malformed SKILL.md -> skipped with a reason in the report, never raises. Duplicate name -> patched only if the content hash changed and the existing skill is import-owned; our own learned skills are never overwritten.

## Tests
Parser strict/tolerant paths, field mapping, hostile frontmatter (huge fields, control characters, path traversal in names), Hermes tree walk on a fake directory, dry-run output, duplicate handling, body-size handling, export round trip.

## Live checks
Dry-run against the real Hermes folder; import two skills; confirm they appear disabled and unreviewed; enable one after review and use it.

## Built (2026-12-12)
* `agents/skill_format.py` (`parse_skill_md`, `to_skill_md`; limits: file 200 KB, frontmatter 20 KB, description 200, body 6,000 with a visible "shortened" note and pointer), `agents/skill_import.py`, `scripts/skills_import.py` (dry run by default; `--apply`; `--list`; `--approve/--reject`).
* Measured on `Project_References/hermes-agent/skills`: 58 SKILL.md files, all parse; scanner risk: 9 low, 37 medium (shell/network), 12 high (flags such as "reads secrets"). Nothing was imported (the database is not running in this session); run `alembic upgrade head`, then the dry run, then `--apply`.
* Imports land unreviewed + disabled; own skills are never overwritten; changed upstream content resets the review.
