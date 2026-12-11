# OpenJarvis: what it is, how it tested, and what Jazper should take from it

Analysed 2026-12-12. Cloned to `Project_References/OpenJarvis` (git-ignored, 196 MB, 1,442 commits, latest commit 2026-12-11, Apache-2.0).
Everything below marked **measured** was run by me on this PC; everything marked **read** comes from reading code/docs, not running it.

## 1. Verdict in four lines
* It is a **mature, well-engineered framework** (about 181,000 lines of source and 150,000 lines of tests), built for *local* models. Its model layer does not fit your cloud-only rule.
* Its **framework ideas do fit**, and several are clearly better than what we have: a local searchable index of your mail/files, loop protection, remembered approvals, traces, a skills standard, a "what leaves this PC" audit.
* It is **not** better than Jazper at what Jazper is for: your own multi-agent company, phone approvals with fingerprint, Hindi/Hinglish, self-healing Google login.
* Take **ideas and small pure-Python pieces**, not the package: its memory store needs a native Rust extension, and parts are Mac/Linux-only.

## 2. What it is
"Personal AI, on personal devices" from Stanford (Hazy Research / Scaling Intelligence Lab). Five building blocks: **Intelligence** (model catalogue), **Engine** (runs models: Ollama, vLLM, llama.cpp, MLX, plus cloud), **Agents** (9 types: simple, orchestrator, ReAct, CodeAct, deep research, morning digest, monitor, operative...), **Tools + Memory**, **Learning** (records traces, learns which model/tool works, optimises skills and prompts).
Around that: a CLI (43 commands), an OpenAI-compatible server, a React/Tauri desktop app, 32 messenger channels, 27 connectors, a scheduler, MCP and agent-to-agent support, a benchmark suite with 42 datasets.

## 3. How I tested it (measured)
Isolated virtual environment inside the reference folder, a throwaway home folder, **no API keys and no network**, analytics off. Nothing touched Jazper.
| Area (their test folder) | Passed | Failed | Why the failures |
|---|---|---|---|
| server | 532 | 0 | |
| agents | 791 | 1 | not inspected |
| tools | 1,037 | 31 | not inspected (looks Windows/shell related) |
| security | 680 | 12 | Windows has no `os.setsid` and no Unix file modes |
| learning | 728 | 11 | missing POSIX tools / subprocess timeouts on Windows |
| connectors | 466 | 12 | Apple-Calendar date format `%-d` does not exist on Windows; temp-file locks |
| core | 329 | 2 | not inspected |
| skills | 312 | 5 | need a running model engine |
| memory | 180 | 40 | **need the native `openjarvis_rust` extension, which I did not build** |
| scheduler, traces, telemetry | all | 0 | |
About **5,000 tests passed, about 114 failed**, and every failure I looked into was a Windows or missing-engine/extension gap, not a logic bug. The CLI starts, lists 56 tools and runs `doctor`.

Hands-on checks of the two pieces that matter most (my own scripts, their code):
* **Knowledge index + hybrid search** (no model): **5,000 emails ingested in 0.9 s**; re-ingesting 500 known emails added 0 (de-duplication works); search took **1.5-7 ms**. English, Hinglish and Hindi (Devanagari) queries each found matching text. A Hindi query did **not** find the English email with the same meaning (keyword search cannot cross languages: that needs a cloud embedding). Their index uses an English stemmer, so Hindi words are matched exactly, not by root.
* **Loop guard**: warns on the 4th identical call and blocks on the 5th; catches A-B-A-B ping-pong; does not trigger on 5 different calls; legitimate repeated searches only get a warning.

## 4. Side by side
| Area | OpenJarvis | Jazper today | Who is ahead |
|---|---|---|---|
| Multi-agent company (CEO, leads, members, meetings, Office view) | single-user agents and operators | yes | **Jazper** |
| Phone app, fingerprint approvals, Tailscale link | messenger channels (32) | own app, Tier-3 biometric | **Jazper** (your own-ecosystem choice) |
| Hindi / Hinglish replies and speech | not a focus | yes, tested | **Jazper** |
| Google login that heals itself, email from the real mailbox | OAuth connectors | yes | **Jazper** |
| Self-check, alerts, nightly quality run | telemetry + benchmarks | yes (built this month) | even |
| **Local searchable index of mail/Drive/calendar** | yes (chunk, de-dupe, FTS5 + vectors, RRF fusion, thread context) | no: every question calls Gmail/Drive live (2.3-2.8 s) | **OpenJarvis** |
| **Loop protection for tool-calling** | yes | only a 4-round limit | **OpenJarvis** |
| **Remembered approvals** (e.g. "always allow deleting mail from noreply@github") | yes, by action pattern with tiers | none: every Tier-2 asks again | **OpenJarvis** |
| **Trace store + analysis** (route, tools, latency, outcome per turn) | yes | partial (logs, nightly run) | **OpenJarvis** |
| **Skills**: open SKILL.md standard, importers (Hermes ~150, OpenClaw ~13,700), capability list, trust tiers | yes | simple DB procedures, but with auto-learning from turns, outcome tracking and history | OpenJarvis for ecosystem, **Jazper** for self-learning |
| **Security scanners** (SSRF, injection, credential stripper, taint, "data boundary" report) | yes | untrusted-content tainting, redaction, secrets manifest; no SSRF guard outside remote | **OpenJarvis** |
| **Quality scoring**: LLM judge with yes/no checklist | yes | keyword/pattern checks only | **OpenJarvis** |
| Morning digest (spoken daily briefing) | yes | no | **OpenJarvis** |
| Declarative scheduled "operators" with persisted state | yes (TOML) | scheduled workers in code | OpenJarvis (convenience) |
| Windows start-up task | per-user scheduled task at logon | same approach | even (confirms our design) |
| Speech back-ends | Cartesia, ElevenLabs, OpenAI, Deepgram (pluggable) | Edge TTS + Groq Whisper | OpenJarvis (fallback chain) |
| Engineering maturity | 678 test files, CI, docs | 610 backend + 332 mobile tests | OpenJarvis |

## 5. Recommended adoptions (nothing is built yet; all need your go-ahead)
Effort tags are my estimates: **S** = under a day, **M** = 1-3 days, **L** = a week or more.

### Phase A: quick, high value
| # | What | Why | Effort | How, in our stack |
|---|---|---|---|---|
| A1 | **Loop guard** in the tool loop | stops an agent burning tokens in a stuck or ping-pong loop; measured behaviour above | S | adapt `agents/loop_guard.py` (about 250 lines, pure Python) into `agents/jasper_tools._rounds`; tests from their `tests/agents` |
| A2 | **Checklist judge** for the quality test set | catches subtle quality problems keywords cannot; one cheap cloud call per task | S | port the `_checklist.py` idea into `evalset/`; judge = a cloud model; keep keyword checks as the fast first pass |
| A3 | **Data-boundary report** ("what leaves this PC") | cloud-only means every prompt, memory text and voice clip goes to some provider; you should see exactly which | S-M | a new Settings screen + `/api/system/data-boundaries` listing: chat model provider, embeddings provider, speech-to-text, TTS, Google, connectors, with what data each receives; model on their `security/data_boundary_audit.py` |
| A4 | **SSRF guard** for any tool that fetches URLs | blocks requests to private/internal addresses | S | adapt `security/ssrf.py` into a shared helper used by MCP/web tools |

### Phase B: the big win
| # | What | Why | Effort | Notes |
|---|---|---|---|---|
| B1 | **Local knowledge index** of Gmail, Drive, Calendar | questions like "what did Kunal say about the offer letter" answered from a local index in milliseconds, offline, without hitting Google limits; the same index later powers a morning digest | L | Use our Postgres (full-text `tsvector` now, `pgvector` when cloud embeddings are chosen) rather than their SQLite + Rust. Copy the **design**: one `Document` schema, de-dupe by id/hash, chunking, hybrid ranking (RRF), thread context, incremental sync. Hindi needs a language-neutral tokenizer; cross-language needs cloud embeddings |
| B2 | **Remembered approvals** | fewer phone prompts without weakening safety | M | **Tier 3 and money/delete-everything stay always-ask.** Only Tier 2, per pattern, with expiry and a revoke screen; every use is audit-logged |
| B3 | **Trace store + analyser** | measure which route (fast / plain / tool) and tool combination works, per query type; feeds the nightly run and later learned routing | M | a `traces` table written by `chat2`; model on `traces/` + `TraceAnalyzer` |

### Phase C: ecosystem and product
| # | What | Why | Effort |
|---|---|---|---|
| C1 | **SKILL.md compatibility + importer** for the Hermes skills (we already have `Hermes-Bot-Mode` in Project_References) | reuse about 150 vetted skills; adopt the open standard | M |
| C2 | **Skill trust tiers + capability list** (do this *before* importing anything from OpenClaw: 13,700 community skills are an injection/malware risk) | unreviewed skills get no dangerous capability and need approval | M |
| C3 | **Morning digest**: a spoken daily briefing (mail, calendar, news) delivered to the phone at a set time | a signature feature for a phone assistant; reuses B1 and our Edge TTS | M |
| C4 | **Speech back-end registry with fallback** (Edge TTS, then another cloud voice) | Edge TTS stalled once for 66 s; a fallback makes voice reliable | S-M (needs a key and your approval for any paid voice) |
| C5 | **Declarative operators** for scheduled bots | easier to add scheduled helpers | M, low priority |

### Phase D: later / research
Skill and prompt optimisation from traces (DSPy, GEPA, "spec search"): needs months of trace data first. Desktop ideas worth borrowing visually: command palette, approval bell, system-pulse indicator, logs page. MCP/A2A *server* so other tools can call Jazper: not needed now.

## 6. What not to take
* **Local engines, hardware detection, energy/FLOPs accounting** (cloud-only rule).
* **32 messenger channels** (own-ecosystem rule).
* **Pearl mining** (a crypto-mining integration): unrelated to an assistant and a security/legal liability.
* **Apple-only connectors** (Calendar, Contacts, Health, Music, iMessage, Notes): this is a Windows PC.
* **Their telemetry and "savings leaderboard"** (PostHog, Supabase): opt-in, but not needed.
* **The package itself as a dependency**: Rust extension, Windows gaps, and 181,000 lines we would have to track.

## 7. Honest limits of this analysis
* I did **not** read all 181,000 lines. I read the architecture docs, the security/skills/learning/connector modules, and ran the tests and demos above.
* I did **not** run an end-to-end chat: that needs a model, and I would not hand your API key to third-party code. So answer quality, agent behaviour and their benchmark scores are **unverified**.
* I did **not** build the Rust extension, run the desktop (Tauri) app, or download any benchmark dataset.
* The 114 failing tests: causes confirmed for about 80; the rest (tools 31, agents 1, core 2) were not inspected.
* The 5,000-email demo is synthetic; real mail is messier. Index freshness (sync) has a cost that the 1.5-7 ms figure does not include.
* Effort tags are estimates.

## 8. Licence and bookkeeping
Apache-2.0. Your rule (CLAUDE.md) says no licence restrictions; I will still keep a short log in `docs/COPIED_FROM_OPENJARVIS.md` (nothing copied yet) and keep their licence header on any file taken, so it can be swapped later if Jazper is ever distributed.

## 9. Decisions needed from you
1. Approve **Phase A** (4 small items)? I recommend yes.
2. **B1 (local mail/Drive index)** is the largest change and the biggest speed win. Go ahead? It stores copies of your mail text on this PC (as Gmail already syncs to it, but it is still new local data).
3. **B2 (remembered approvals)**: comfortable with Tier-2-only, pattern-scoped, expiring?
4. **C1/C2**: import Hermes skills first (vetted), and never OpenClaw until trust tiers exist?

## Appendix: where to look in their repo (`Project_References/OpenJarvis/src/openjarvis/`)
`agents/loop_guard.py` | `connectors/{pipeline,chunker,store,hybrid_search,sync_engine}.py` | `tools/approval_store.py` | `security/{ssrf,injection_scanner,credential_stripper,taint,data_boundary_audit,boundary}.py` | `skills/{parser,importer,security,manager}.py` | `traces/` and `learning/` | `evals/scorers/_checklist.py` | `agents/morning_digest.py` + `tools/digest_collect.py` | `operators/data/*.toml` | `speech/*_tts.py` | `deploy/windows/jarvis-service.ps1`.
