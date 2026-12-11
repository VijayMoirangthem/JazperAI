"""C3: phone digest (store, plain speakable text, localized fallback, delivery that never blocks, time conversion)."""
import asyncio

import pytest

from api.routes import remote
from core.services import briefing_service as bs
from core.services import digest_store as ds


@pytest.fixture(autouse=True)
def _tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(ds, "DB_PATH", tmp_path / "d.db")
    bs._last_id.clear()


def test_store_add_latest_read_history():
    assert ds.latest() is None
    a = ds.add("morning", "Good morning. Two events.", "english")
    b = ds.add("evening", "Good evening.", "english")
    assert ds.latest()["id"] == b
    assert [h["id"] for h in ds.history()] == [b, a]
    assert ds.mark_read(b) is True and ds.mark_read(b) is False
    assert ds.history()[0]["read_at"]


def test_store_purges_old_rows():
    ds.add("morning", "old", "english")
    import sqlite3
    c = sqlite3.connect(ds.DB_PATH)
    c.execute("UPDATE digests SET created_at='2020-01-01T00:00:00+00:00'")
    c.commit(); c.close()
    ds.add("morning", "new", "english")
    assert [h["preview"] for h in ds.history()] == ["new"]


def test_language_setting_validates_and_defaults():
    assert ds.get_language() == "english"
    assert ds.set_language("hinglish") == "hinglish"
    assert ds.get_language() == "hinglish"
    with pytest.raises(ValueError):
        ds.set_language("klingon")


@pytest.mark.parametrize("lang,needle", [("english", "unread emails"), ("hinglish", "unread email hain"), ("hindi", "अपठित")])
def test_fallback_is_plain_and_localized(lang, needle):
    data = {"calendar": {"count": 2}, "email": {"unread": 4}, "jobs": {"total": 3}, "approvals": {"pending": 1}}
    text = bs._fallback_format("morning", "Monday, 01 December 2026", data, lang)
    assert needle in text
    assert "*" not in text and "_" not in text          # no markdown for the speaker to read out
    assert "Monday" in text


def test_fallback_without_data_is_just_a_greeting():
    text = bs._fallback_format("evening", "Monday", {}, "english")
    assert text.startswith("Good evening")


def test_deliver_stores_for_phone_and_survives_everything_else_failing(monkeypatch):
    sent = []

    async def boom(*a, **k):
        raise RuntimeError("db down")

    async def fake_push(title, body, data=None, channel="general"):
        sent.append((title, data))

    from core import push
    from memory.db import aio
    monkeypatch.setattr(aio, "execute", boom)
    monkeypatch.setattr(push, "send", fake_push)

    async def run():
        res = await bs._deliver("morning", "Good morning.")
        await asyncio.sleep(0)
        return res

    ok, err = asyncio.run(run())
    assert ok is True and err is None
    assert ds.latest()["text"] == "Good morning."
    assert sent and sent[0][1]["type"] == "digest" and sent[0][1]["id"] == str(ds.latest()["id"])


def test_deliver_reports_failure_if_store_unwritable(monkeypatch):
    def bad(*a, **k):
        raise OSError("disk")
    monkeypatch.setattr(ds, "add", bad)
    ok, err = asyncio.run(bs._deliver("morning", "x"))
    assert ok is False and "disk" in err


@pytest.mark.parametrize("hhmm", ["07:30", "00:00", "23:59", "02:15"])
def test_local_utc_roundtrip(hhmm):
    h, m = remote._to_utc(hhmm)
    assert 0 <= h < 24 and 0 <= m < 60
    assert remote._to_local(h, m) == hhmm


@pytest.mark.parametrize("bad", ["24:00", "10:75"])
def test_to_utc_rejects_out_of_range(bad):
    with pytest.raises(ValueError):
        remote._to_utc(bad)


def test_prompt_asks_for_plain_text(monkeypatch):
    seen = {}

    class R:
        content = "Good morning VJ."

    class P:
        async def chat(self, messages, **k):
            seen["system"] = messages[0]["content"]
            return R()

    import core.providers.ai_provider as ap
    monkeypatch.setattr(ap, "ai_provider", P())
    ds.set_language("hinglish")
    out = asyncio.run(bs._format_briefing("morning", {"approvals": {"pending": 2}}))
    assert out == "Good morning VJ."
    assert "no markdown" in seen["system"] and "Hinglish" in seen["system"]
