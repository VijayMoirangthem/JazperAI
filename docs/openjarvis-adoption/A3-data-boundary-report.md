# A3. Data-boundary report: "what leaves this PC"

**Effort:** S-M. **Depends on:** nothing (it gains entries as other items add data flows).

## Goal
With cloud-only models, every chat, memory text and voice clip goes somewhere. You should be able to open one screen and see exactly where, what data, and how to turn each off, derived from the *actual configuration*, not from a hand-written claim.

## Evidence
* Theirs: `jarvis scan --data-boundaries` (`security/data_boundary_audit.py`): a configuration diagnostic returning findings with status fail/warn/info, JSON with a schema version, paths redacted by default. It reads configuration and the existence of files, never private content.
* Ours: nothing equivalent; the answer to "where does my data go?" is scattered across `.env`, the vault, the provider table and the connector list.

## Design
`core/data_boundaries.py` builds a list of **flows**: `{id, name, destination, data, when, status (active|configured|off), how_to_disable, risk (info|notice|warn)}`. Sources of truth:
| Flow | Derived from | Data that leaves |
|---|---|---|
| Chat models | `shared.llm_providers` / routing chains with keys present | your messages, the system prompt, tool results sent to the model |
| Speech-to-text | Groq key present | voice clips |
| Text-to-speech | Edge TTS always on when voice is used | the text of replies that are spoken (sent to Microsoft) |
| Memory embeddings | `EMBEDDING_*` + `memory_space_ok()` | sanitised memory texts |
| Google (Gmail, Drive, Calendar) | stored Google tokens | API calls both ways; B1 stores a local copy |
| MCP connectors | enabled connectors | whatever each tool is given |
| Phone link | Tailscale serve status | end-to-end encrypted traffic phone<->PC; nothing public |
| Local stores | files under `storage/` | (stays on the PC) mail index, traces, logs, rules: sizes shown |
| Telemetry/analytics | none exist | "nothing is sent" is itself a finding |
Rules: *warn* for a flow that sends content to a third party with no per-item approval (for example TTS text); *notice* for configured-but-unused; *info* for local-only. The endpoint never returns keys or content, only names and counts.
API: `GET /api/system/data-boundaries` (local) and `GET /remote/v1/data-boundaries` (phone). UI: mobile screen "Data boundaries" under Settings > System; desktop panel entry later.
Adding a flow = one entry in a registry list, so B1/B3/C3/C4 each register theirs.

## Failure modes
A flow we forgot to register is invisible -> a guard test fails if any module imports an HTTP client to a non-local host without a registered flow? (Not feasible exactly; instead a test lists the known outbound modules and fails when a new one appears, forcing a decision.)

## Tests
Each flow's status from fake config/provider rows; no secret or content in the output (scan the JSON for key-like strings); stable ordering; schema version; the outbound-modules guard test; phone endpoint handler.

## Acceptance
Screen lists every provider actually configured on this PC with its data and a disable hint; verified live by comparing with what you know you use.
