"""B3: per-turn traces record the route, tools and timings of each chat turn, never any text, and never slow a reply."""
import asyncio
import json
import sqlite3
import time

import pytest

from agents import fastpaths, jasper_tools, orgchart
from api.routes import chat2
from core import finops, traces
from core.llm.types import Usage
from memory import consolidate


# ---------------------------------------------------------------- store and analyser

@pytest.fixture
def db(tmp_path):
    return tmp_path / "t.db"


def _row(**kw):
    base = {"ts": time.time(), "channel": "phone", "slug": "jasper", "route": "plain", "lang": "english", "model": "m", "tier": "light", "tokens_in": 10, "tokens_out": 5,
            "first_event_s": 0.1, "first_text_s": 0.5, "total_s": 1.0, "tools": "[]", "tool_errors": 0, "loop_blocked": 0, "memory_used": 0, "user_chars": 10, "reply_chars": 20, "error": ""}
    return {**base, **kw}


def test_write_and_summary_maths(db):
    for i, ft in enumerate([0.2, 0.4, 0.6, 0.8, 1.0]):
        assert traces.write_row(_row(first_text_s=ft, total_s=ft + 1), db)
    traces.write_row(_row(route="plain_fallback", first_text_s=3.0, total_s=5.0, tools='["list_org","list_org"]', tool_errors=1), db)
    traces.write_row(_row(route="error", error="provider down", first_text_s=None), db)
    traces.write_row(_row(route="tool", lang="hinglish", tools='["web_search"]', loop_blocked=1), db)
    s = traces.summary(7, db)
    assert s["turns"] == 8 and s["by_route"]["plain"]["turns"] == 5
    assert s["by_route"]["plain"]["first_text_p50_s"] == 0.6
    assert s["plain_fallback_rate"] == round(1 / 6, 3) and s["error_rate"] == round(1 / 8, 3)
    assert s["loop_blocks"] == 1 and s["by_language"]["hinglish"]["turns"] == 1
    assert s["tools_by_use"][0] == {"tool": "list_org", "uses": 2, "turns_with_error": 1}
    assert s["top_errors"] == [{"code": "provider down", "n": 1}]
    assert s["tokens_in"] == 80


def test_empty_database_summary(db):
    assert traces.summary(7, db)["turns"] == 0


def test_window_and_retention(db):
    traces.write_row(_row(ts=time.time() - 10 * 86400), db)
    traces.write_row(_row(ts=time.time() - 200 * 86400), db)
    traces.write_row(_row(), db)
    assert traces.summary(7, db)["turns"] == 1 and traces.summary(30, db)["turns"] == 2
    assert traces.purge(90, db) == 1 and traces.summary(365, db)["turns"] == 2
    traces.wipe(db)
    assert traces.summary(365, db)["turns"] == 0


def test_compare_before_and_after_a_change(db):
    split = time.time() - 3600
    for _ in range(3):
        traces.write_row(_row(ts=split - 100, first_text_s=2.0, total_s=3.0), db)
        traces.write_row(_row(ts=split + 100, first_text_s=0.5, total_s=1.0), db)
    c = traces.compare(split, path=db)
    assert c["before"]["turns"] == 3 and c["after"]["turns"] == 3 and c["diff"]["first_text_p50_s"] == -1.5


def test_a_broken_database_never_raises(tmp_path):
    bad = tmp_path / "dir"
    bad.mkdir()  # a directory where a file is expected
    assert traces.write_row(_row(), bad) is False
    assert traces.summary(7, bad)["turns"] == 0
    assert traces.purge(90, bad) == 0


def test_no_message_text_columns_exist(db):
    traces.write_row(_row(), db)
    cols = {r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(turns)")}
    assert not cols & {"text", "prompt", "message", "reply", "content", "user_text", "reply_text"}


# ---------------------------------------------------------------- observing the event stream

def test_observe_line_builds_the_trace():
    t = traces.TurnTrace(slug="jasper")
    for ev in ({"t": "speaker"}, {"t": "delta", "text": "Hello"}, {"t": "delta", "text": " there"}, {"t": "tool", "name": "list_org", "status": "running"},
               {"t": "tool", "name": "list_org", "status": "ok"}, {"t": "tool", "name": "x", "status": "error"},
               {"t": "done", "usage": {"provider": "p", "model": "mm", "input_tokens": 7, "output_tokens": 3}}):
        traces.observe_line(t, json.dumps(ev))
    assert t.reply_chars == 11 and t.first_text_s is not None and t.first_event_s is not None
    assert t.tools == ["list_org", "x"] and t.tool_errors == 1 and (t.model, t.tokens_in, t.tokens_out) == ("mm", 7, 3)
    traces.observe_line(t, "not json")  # ignored
    traces.observe_line(t, json.dumps({"t": "error", "message": "boom"}))
    assert t.route == "error" and t.error == "boom"
    traces.observe_line(None, "{}")  # no trace: no-op


def test_note_outside_a_turn_is_a_noop_and_disable_works(monkeypatch):
    traces.note(route="fast")
    monkeypatch.setenv("TRACES_ENABLED", "0")
    t, tok = traces.begin(slug="x")
    assert t is None and traces.current() is None
    traces.end(tok)


async def test_concurrent_requests_do_not_share_a_trace():
    seen = {}

    async def turn(name, delay):
        t, tok = traces.begin(slug=name)
        await asyncio.sleep(delay)
        traces.note(route="tool" if name == "a" else "fast")
        seen[name] = traces.current().route
        traces.end(tok)

    await asyncio.gather(turn("a", 0.02), turn("b", 0.01))
    assert seen == {"a": "tool", "b": "fast"}


async def test_fire_does_not_delay_the_caller(monkeypatch):
    def slow_write(row, path=None):
        time.sleep(0.3)
        return True

    monkeypatch.setattr(traces, "write_row", slow_write)
    t = traces.TurnTrace()
    t0 = time.monotonic()
    traces.fire(t)
    assert time.monotonic() - t0 < 0.1
    await asyncio.sleep(0.4)


# ---------------------------------------------------------------- integration with chat2 (one correct row per route, no text)

class FakeRouter:
    def __init__(self, script):
        self.script = script

    async def stream(self, req):
        step = self.script.pop(0) if self.script else ["ok"]
        if isinstance(step, Exception):
            raise step
        for piece in step:
            yield piece
        yield Usage(provider="fake", model="m", input_tokens=10, output_tokens=5)


class _Ctx:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def env(monkeypatch):
    fired = []

    async def over_cap(slug):
        return False

    async def record_call(*a, **k):
        return None

    async def no_recall(*a, **k):
        return {}

    async def noop(*a, **k):
        return None

    async def loop(r, system, msgs, tier, agent="jasper", only=None):
        yield {"tool": {"name": "list_org", "label": "list_org", "status": "running"}}
        yield {"tool": {"name": "list_org", "label": "list_org", "status": "ok", "result": "x"}}
        yield {"delta": "from the tool loop"}
        yield {"usage": Usage(provider="loop", model="lm")}

    monkeypatch.setattr(orgchart, "over_cap", over_cap)
    monkeypatch.setattr(orgchart, "record_call", record_call)
    monkeypatch.setattr(consolidate, "recall_multi", no_recall)
    monkeypatch.setattr(consolidate, "consolidate_turn", noop)
    monkeypatch.setattr(jasper_tools, "stream_with_tools", loop)
    monkeypatch.setattr(jasper_tools, "has_tools", lambda slug: True)
    monkeypatch.setattr(chat2, "announce", lambda *a, **k: None)
    monkeypatch.setattr(chat2.registry, "routable", lambda slug: None)
    monkeypatch.setattr(finops, "attribute", lambda *a, **k: _Ctx())
    monkeypatch.setattr(traces, "fire", lambda t: fired.append(t))
    return fired


async def _run(router, text, channel="app"):
    return [json.loads(x) async for x in chat2._speak(router, "jasper", [], text, [], channel=channel)]


async def test_plain_route(env):
    await _run(FakeRouter([["Doing great."]]), "how are you doing today", "phone")
    assert len(env) == 1
    t = env[0]
    assert (t.route, t.channel, t.lang, t.plain_tried) == ("plain", "phone", "english", True) and t.reply_chars == 12 and t.user_chars == 23
    assert t.first_text_s is not None and t.tier == "light" and t.model == "m" and t.tokens_in == 10


async def test_plain_fallback_route(env):
    await _run(FakeRouter([["TOOLS"]]), "explain recursion in two lines")
    t = env[0]
    assert t.route == "plain_fallback" and t.tools == ["list_org"]


async def test_tool_route(env):
    await _run(FakeRouter([]), "delegate this to the team lead please")
    t = env[0]
    assert t.route == "tool" and not t.plain_tried and t.tools == ["list_org"] and t.model == "lm"


async def test_fast_route(env, monkeypatch):
    async def gen():
        yield {"delta": "deterministic"}

    monkeypatch.setattr(fastpaths, "match", lambda *a, **k: (lambda: gen()))
    await _run(FakeRouter([]), "system status")
    assert env[0].route == "fast"


async def test_error_route_and_language(env, monkeypatch):
    async def boom(r, system, msgs, tier, agent="jasper", only=None):
        raise RuntimeError("provider exploded")
        yield  # pragma: no cover

    monkeypatch.setattr(jasper_tools, "stream_with_tools", boom)
    ev = await _run(FakeRouter([]), "yaar yeh kaam team lead ko delegate kar do bhai")
    assert any(e["t"] == "error" for e in ev)
    t = env[0]
    assert t.route == "error" and "exploded" in t.error and t.lang == "hinglish"


async def test_the_row_written_holds_no_text(env, db):
    secret_prompt = "please remember my secret passphrase is swordfish99"
    await _run(FakeRouter([]), secret_prompt)
    traces.write_row(env[0].row(), db)
    raw = db.read_bytes()
    assert b"swordfish99" not in raw and b"passphrase" not in raw and b"from the tool loop" not in raw
