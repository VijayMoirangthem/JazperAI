# C3. Phone digest (the existing briefing, delivered to your phone, spoken)

**Effort:** M. **Depends on:** [B1](B1-knowledge-index.md) for speed (works without it). Decision [D5](01-decisions.md#d5-c3-extends-the-existing-briefing-service-it-does-not-add-a-new-digest-agent).

## Goal
At a time you choose, Jasper prepares a short briefing (today's calendar, important mail, open approvals, system health), in your language, and delivers it where you are: a phone notification, a digest screen and a spoken version you can play.

## Evidence
* Ours: `core/services/briefing_service.py` already collects calendar, email and jobs, formats with a model in Jazper's voice (with a deterministic fallback) and records history, scheduled at morning/evening. **Delivery is Telegram** (`telegram_service.send_message`), which is off by your decision, so today the briefing is generated and never reaches you.
* Theirs: `agents/morning_digest.py` + `tools/digest_collect.py` + `digest_store.py`: a scheduled agent that collects, writes the digest and plays it with TTS.

## Design
Keep the collection and formatting; replace the delivery.
* **Delivery channel interface** in `briefing_service`: `deliver(digest)` -> `PhoneDelivery` (default) and `TelegramDelivery` (kept but off). Failure of one never blocks the other.
* **Digest store:** `storage/state/digests.db` (SQLite): `id, kind (morning|evening), created_at, language, text, audio_ready, read_at`.
* **Phone delivery:** insert a notification (`type: "digest"`, existing events feed -> the phone's listener shows it; channel `digest`), tapping opens `app/digest.tsx`: shows the text and a Play button (uses the existing `/remote/v1/voice/speak` + speech pipeline, sentence by sentence). Endpoints: `GET /remote/v1/digest/latest`, `POST /remote/v1/digest/{id}/read`.
* **Language:** `briefing.language` = auto | english | hinglish | hindi (default Hinglish if your recent messages are Hinglish, via `core/language.detect`); the formatter prompt gets the language directive already used by chat; the fallback text is localized.
* **Content sources:** calendar (existing), mail via the index when available (important = unread from people you replied to recently, plus mail with action words), pending approvals count, system health (self-check problems), nightly-eval regression if any. No raw email bodies in the digest, only sender + subject + one-line gist.
* **Schedule and settings:** `briefing.enabled`, `briefing.morning_time` (default 07:30), `evening_time`; phone Settings toggle and time; "Send now" button; skipped when the PC is asleep and sent on wake if within 2 hours.
* **Operators (C5):** the digest becomes the first declarative operator when C5 exists.

## Privacy
Digest text is generated from your data by the cloud chat model (same boundary as chat; listed in A3); audio is produced by the TTS provider from the digest text (listed in A3). Stored digests auto-delete after 30 days.

## Failure modes
Model down -> deterministic localized fallback text; Google reconnect needed -> the digest says so instead of omitting mail silently; TTS down -> text-only with a note; phone offline -> notification arrives when the listener reconnects (events feed has a cursor).

## Tests
Collection with fakes; formatting in each language (fake model + fallback); delivery interface (phone ok / Telegram off / one failing); store; endpoints; schedule logic (time window, wake catch-up, no double send); privacy (no email bodies); mobile helpers (language label, play state).

## Live checks
"Send now" produces a notification, the digest opens, Play speaks it in your language, and the scheduled run fires at the set time.
