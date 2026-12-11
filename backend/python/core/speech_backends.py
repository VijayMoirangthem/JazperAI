"""Text-to-speech back-ends with a fallback chain and a circuit breaker.

Idea from OpenJarvis speech/ (interchangeable back-ends found by availability); implementation is ours.
  * edge          : Microsoft Edge online voices (free, unofficial). The default, as before.
  * openai_compat : any OpenAI-style POST {base}/audio/speech. Only exists when TTS_FALLBACK_BASE_URL and TTS_FALLBACK_API_KEY are both set,
                    so by default nothing new is sent anywhere. Choosing a paid provider is the founder's decision.
A back-end that failed 3 times within 2 minutes is skipped for 5 minutes, then gets one trial request. If every back-end is skipped the first
is tried anyway (the breaker is advice, never a reason to stay silent). See docs/openjarvis-adoption/C4-speech-fallback.md.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Callable

log = logging.getLogger("jasper.speech")

FAILS_TO_OPEN, WINDOW_S, OPEN_S = 3, 120.0, 300.0
DEFAULT_CHAIN = "edge,openai_compat"


class Breaker:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.fails: list[float] = []
        self.opened_at: float | None = None
        self.trial = False
        self.last_error = ""

    def allows(self) -> bool:
        if self.opened_at is None:
            return True
        if self.clock() - self.opened_at >= OPEN_S and not self.trial:
            self.trial = True            # half-open: exactly one trial request
            return True
        return False

    def ok(self) -> None:
        self.fails.clear()
        self.opened_at, self.trial = None, False

    def fail(self, err: str = "") -> None:
        now = self.clock()
        self.last_error = err[:120]
        self.fails = [t for t in self.fails if now - t <= WINDOW_S] + [now]
        if self.trial or len(self.fails) >= FAILS_TO_OPEN:
            self.opened_at, self.trial = now, False

    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        return "half-open" if self.clock() - self.opened_at >= OPEN_S else "open"


class EdgeBackend:
    name = "edge"

    def configured(self) -> bool:
        return True

    def speaks(self, lang: str) -> bool:
        return True

    async def synth(self, text: str, voice: str, lang: str, timeout_s: float) -> bytes:
        import edge_tts

        async def attempt() -> bytes:
            buf = bytearray()
            async for chunk in edge_tts.Communicate(text, voice).stream():
                if chunk["type"] == "audio":
                    buf += chunk["data"]
            return bytes(buf)
        return await asyncio.wait_for(attempt(), timeout=timeout_s)   # a stalled connection once held a reply for 66 s


class OpenAICompatBackend:
    name = "openai_compat"

    def __init__(self, env: dict | None = None):
        self.env = env if env is not None else os.environ

    def _get(self, k: str) -> str:
        return (self.env.get(k) or "").strip()

    def configured(self) -> bool:
        return bool(self._get("TTS_FALLBACK_BASE_URL") and self._get("TTS_FALLBACK_API_KEY"))

    def speaks(self, lang: str) -> bool:
        return True

    async def synth(self, text: str, voice: str, lang: str, timeout_s: float) -> bytes:
        import httpx
        base = self._get("TTS_FALLBACK_BASE_URL").rstrip("/")
        body = {"model": self._get("TTS_FALLBACK_MODEL") or "tts-1", "input": text, "voice": self._get("TTS_FALLBACK_VOICE") or "alloy", "response_format": "mp3"}
        async with httpx.AsyncClient(timeout=timeout_s) as c:
            r = await c.post(f"{base}/audio/speech", json=body, headers={"Authorization": f"Bearer {self._get('TTS_FALLBACK_API_KEY')}"})
        if r.status_code != 200 or not r.content:
            raise RuntimeError(f"HTTP {r.status_code}")
        if r.headers.get("content-type", "").split(";")[0].strip() not in ("audio/mpeg", "audio/mp3"):
            raise RuntimeError("provider returned a format other than MP3")
        return r.content


BACKENDS: dict[str, object] = {"edge": EdgeBackend(), "openai_compat": OpenAICompatBackend()}
BREAKERS: dict[str, Breaker] = {n: Breaker() for n in BACKENDS}


def chain() -> list[str]:
    order = [n.strip() for n in (os.environ.get("TTS_CHAIN") or DEFAULT_CHAIN).split(",") if n.strip() in BACKENDS]
    return [n for n in dict.fromkeys(order) if BACKENDS[n].configured()] or ["edge"]


def lang_of(voice: str) -> str:
    return voice.split("-", 1)[0].lower() if "-" in voice else "en"


async def synth(text: str, voice: str, attempts: int = 3, per_attempt_s: float = 6.0, sleep=asyncio.sleep) -> tuple[bytes, str]:
    """Audio and the name of the back-end that produced it. Raises RuntimeError when every back-end failed."""
    lang = lang_of(voice)
    names = [n for n in chain() if BACKENDS[n].speaks(lang)]
    ready = [n for n in names if BREAKERS[n].allows()]
    if not ready:
        ready = names[:1]               # all skipped: still try, silence is worse than a slow reply
    last: Exception | None = None
    for idx, name in enumerate(ready):
        be, br = BACKENDS[name], BREAKERS[name]
        tries = attempts if idx == len(ready) - 1 else 1     # a spare back-end waits behind this one: do not burn the whole budget here
        for i in range(tries):
            try:
                data = await be.synth(text, voice, lang, per_attempt_s)
                if data:
                    br.ok()
                    return data, name
                last = RuntimeError("no audio received")
            except Exception as e:  # noqa: BLE001 - any failure or timeout of a remote service moves on
                last = e
            if i < tries - 1:
                await sleep(0.3 * (i + 1))
        br.fail(str(last) if last else "")
        log.warning("tts back-end %s failed: %s", name, str(last)[:100])
    raise RuntimeError(str(last) if last else "no speech back-end available")


def status() -> list[dict]:
    """For the self-check and the data-boundary report."""
    return [{"name": n, "configured": BACKENDS[n].configured(), "in_chain": n in chain(), "state": BREAKERS[n].state(), "last_error": BREAKERS[n].last_error}
            for n in BACKENDS]
