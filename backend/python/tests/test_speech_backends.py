"""C4: TTS chain, circuit breaker, language filter, status, and that voice2.synth_complete keeps its old behaviour."""
import asyncio

import pytest
from fastapi import HTTPException

from core import speech_backends as sb


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Fake:
    def __init__(self, name, results, configured=True, langs=None):
        self.name, self.results, self._conf, self.langs, self.calls = name, list(results), configured, langs, 0

    def configured(self):
        return self._conf

    def speaks(self, lang):
        return self.langs is None or lang in self.langs

    async def synth(self, text, voice, lang, timeout_s):
        self.calls += 1
        r = self.results.pop(0) if self.results else b"audio"
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture()
def be(monkeypatch):
    monkeypatch.delenv("TTS_CHAIN", raising=False)
    fakes = {"edge": Fake("edge", []), "openai_compat": Fake("openai_compat", [])}
    monkeypatch.setattr(sb, "BACKENDS", fakes)
    monkeypatch.setattr(sb, "BREAKERS", {n: sb.Breaker(Clock()) for n in fakes})
    return fakes


async def nosleep(_):
    return None


def go(**k):
    return asyncio.run(sb.synth("hello", "en-US-AriaNeural", sleep=nosleep, **k))


def test_first_backend_wins(be):
    assert go() == (b"audio", "edge") and be["openai_compat"].calls == 0


def test_falls_back_when_first_fails_and_does_not_retry_it_many_times(be):
    be["edge"].results = [RuntimeError("down")] * 5
    data, name = go()
    assert name == "openai_compat" and be["edge"].calls == 1          # a spare exists: one try, then move on


def test_single_backend_keeps_all_retries(be):
    be["openai_compat"]._conf = False
    be["edge"].results = [RuntimeError("x"), RuntimeError("y"), b"ok"]
    assert go() == (b"ok", "edge") and be["edge"].calls == 3


def test_everything_fails_raises(be):
    be["edge"].results = [RuntimeError("e")] * 9
    be["openai_compat"].results = [RuntimeError("o")] * 9
    with pytest.raises(RuntimeError):
        go()


def test_empty_audio_counts_as_failure(be):
    be["edge"].results = [b""]
    assert go()[1] == "openai_compat"


def test_unconfigured_backend_is_absent(be):
    be["openai_compat"]._conf = False
    assert sb.chain() == ["edge"]


def test_chain_order_from_env_and_unknown_names_ignored(be, monkeypatch):
    monkeypatch.setenv("TTS_CHAIN", "openai_compat, nonsense, edge")
    assert sb.chain() == ["openai_compat", "edge"]
    assert go()[1] == "openai_compat"


def test_empty_chain_defaults_to_edge(be, monkeypatch):
    monkeypatch.setenv("TTS_CHAIN", "nonsense")
    assert sb.chain() == ["edge"]


def test_language_filter_skips_backend_that_cannot_speak_it(be):
    be["edge"].langs = {"en"}
    be["openai_compat"].langs = {"hi"}
    data, name = asyncio.run(sb.synth("namaste", "hi-IN-SwaraNeural", sleep=nosleep))
    assert name == "openai_compat" and be["edge"].calls == 0


def test_breaker_opens_after_three_failures_then_recovers_with_a_trial(be):
    clock = Clock()
    sb.BREAKERS["edge"] = sb.Breaker(clock)
    be["edge"].results = [RuntimeError("e")] * 3
    for _ in range(3):
        assert go()[1] == "openai_compat"
    assert sb.BREAKERS["edge"].state() == "open"
    calls = be["edge"].calls
    assert go()[1] == "openai_compat" and be["edge"].calls == calls     # skipped while open
    clock.t += sb.OPEN_S + 1
    assert sb.BREAKERS["edge"].state() == "half-open"
    assert go()[1] == "edge"                                            # the trial succeeds and closes it
    assert sb.BREAKERS["edge"].state() == "closed"


def test_failed_trial_reopens(be):
    clock = Clock()
    br = sb.Breaker(clock)
    sb.BREAKERS["edge"] = br
    for _ in range(3):
        br.fail("x")
    clock.t += sb.OPEN_S + 1
    assert br.allows() and not br.allows()          # exactly one trial at a time
    br.fail("still down")
    assert br.state() == "open"


def test_failures_outside_the_window_do_not_open(be):
    clock = Clock()
    br = sb.Breaker(clock)
    br.fail("a"); clock.t += sb.WINDOW_S + 1
    br.fail("b"); clock.t += sb.WINDOW_S + 1
    br.fail("c")
    assert br.state() == "closed"


def test_all_open_still_tries_the_first(be):
    for n in be:
        for _ in range(3):
            sb.BREAKERS[n].fail("x")
    assert go()[1] == "edge"


def test_status_reports_state_and_configuration(be):
    be["openai_compat"]._conf = False
    st = {s["name"]: s for s in sb.status()}
    assert st["edge"]["state"] == "closed" and st["openai_compat"]["configured"] is False and st["openai_compat"]["in_chain"] is False


def test_openai_compat_is_absent_without_both_settings():
    assert not sb.OpenAICompatBackend({}).configured()
    assert not sb.OpenAICompatBackend({"TTS_FALLBACK_BASE_URL": "https://x/v1"}).configured()
    assert sb.OpenAICompatBackend({"TTS_FALLBACK_BASE_URL": "https://x/v1", "TTS_FALLBACK_API_KEY": "k"}).configured()


def test_openai_compat_posts_and_checks_format(monkeypatch):
    import httpx
    seen = {}

    def handler(req: httpx.Request):
        seen["url"], seen["auth"], seen["body"] = str(req.url), req.headers["authorization"], req.content
        return httpx.Response(200, content=b"MP3", headers={"content-type": "audio/mpeg"})

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(handler), **k))
    b = sb.OpenAICompatBackend({"TTS_FALLBACK_BASE_URL": "https://x/v1/", "TTS_FALLBACK_API_KEY": "k"})
    assert asyncio.run(b.synth("hi", "en-US-AriaNeural", "en", 5)) == b"MP3"
    assert seen["url"] == "https://x/v1/audio/speech" and seen["auth"] == "Bearer k" and b"tts-1" in seen["body"]

    monkeypatch.setattr(httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"x", headers={"content-type": "audio/wav"})), **k))
    with pytest.raises(RuntimeError):
        asyncio.run(b.synth("hi", "en-US-AriaNeural", "en", 5))


def test_synth_complete_returns_502_when_everything_fails(be):
    from api.routes import voice2
    be["edge"].results = [RuntimeError("e")] * 9
    be["openai_compat"].results = [RuntimeError("o")] * 9
    with pytest.raises(HTTPException) as e:
        asyncio.run(voice2.synth_complete("hi", "en-US-AriaNeural", attempts=1))
    assert e.value.status_code == 502


def test_fallback_host_is_listed_in_the_boundary_report():
    from core import data_boundaries as db
    flows = db._text_to_speech({"tts_fallback_host": "api.example.com"})
    assert [f["id"] for f in flows] == ["tts", "tts_fallback"] and flows[1]["destination"] == "api.example.com"
    assert [f["id"] for f in db._text_to_speech({})] == ["tts"]
