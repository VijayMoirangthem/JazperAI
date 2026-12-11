# C4. Speech back-end registry with fallback

**Effort:** S-M. **Depends on:** nothing. Needs your approval before any **paid** voice is configured.

## Goal
Spoken replies and voice notes keep working when one speech provider stalls or fails, and the choice of provider is configuration, not code.

## Evidence
* Ours: text-to-speech is Edge TTS only (free, unofficial); on 2026-11-13 one request stalled for 66 s and another dropped mid-stream (both mitigated with retries and a 6 s per-attempt limit in `voice2.synth_complete`, but a hard outage still means no voice). Speech-to-text is Groq Whisper only (retry once, then a clear 503).
* Theirs: `speech/` registry with interchangeable back-ends (Cartesia, ElevenLabs, OpenAI TTS, Deepgram, ...) discovered by availability.

## Design
`core/speech_backends.py`:
* `TTSBackend` protocol: `name`, `async synth(text, voice, lang) -> bytes`, `configured() -> bool`, `voices_for(lang)`.
* Backends: `edge` (current, default), `openai_compat` (any OpenAI-style `/audio/speech`: OpenAI, and others that copy it), optional `elevenlabs`/`cartesia` later. Keys come from the vault; **a backend without a key is simply absent**.
* **Chain + circuit breaker:** order from config (`speech.tts_chain = edge, openai_compat`); each backend has a breaker (3 failures in 2 minutes -> skip for 5 minutes, then a trial request); `synth_complete` tries the chain in order within a total time budget (8 s) and returns the first success with the backend name (shown in traces).
* Language-aware: Hindi/Hinglish voices per backend (`hi-IN-*` for Edge); a backend that cannot speak the language is skipped for that request.
* Same for speech-to-text: `stt_chain = groq, (optional second cloud provider)`; no local fallback (cloud-only).
* Health: breaker state feeds the self-check ("Speech service": degraded vs down) and A3 lists each configured backend.

## Failure modes
All backends down -> existing clear error; the phone shows text without audio. Provider returns audio in another format -> normalised to MP3 or rejected with a clear error.

## Tests
Chain order, first-success, skip unconfigured, breaker open/half-open/close with a fake clock, total time budget, language filtering, health reporting, existing `synth_complete` retry tests still pass.

## Live checks
Simulate an Edge TTS outage (block the host); confirm the fallback voice or a clean text-only reply, and that the breaker recovers.

## Built (2026-12-12)
* `core/speech_backends.py`: `Breaker` (3 failures in 2 min -> skipped 5 min -> one trial), `EdgeBackend`, `OpenAICompatBackend` (exists only when `TTS_FALLBACK_BASE_URL` and `TTS_FALLBACK_API_KEY` are set), `chain()` from `TTS_CHAIN` (default `edge,openai_compat`), `synth()`, `status()`. `voice2.synth_complete` now calls it, so the old retries (3 x 6 s on the last/only back-end) are unchanged when no fallback is configured.
* **No fallback provider is configured.** Out of the box behaviour is identical to before. Naming and paying for a second voice provider is your decision; the data-boundary report lists it as soon as it is set.
* Not built: speech-to-text chain (only one cloud STT is in use; the registry pattern is the same and can be added when a second provider is chosen), breaker state in the self-check (the existing passive TTS health signal still works), and the streaming `/speak` route stays Edge-only (it cannot be retried once streaming).
