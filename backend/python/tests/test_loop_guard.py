"""A1: the loop guard stops repeated calls and ping-pong, warns first, fails open, is per request."""
import json

import pytest

from agents import jasper_tools, loop_guard
from agents.loop_guard import Config, LoopGuard
from core.llm.types import Usage


def test_identical_calls_ok_ok_warn_block():
    g = LoopGuard()
    acts = [g.check("web_search", {"q": "x"}).action for _ in range(4)]
    assert acts == ["ok", "ok", "warn", "block"]


def test_argument_order_does_not_matter():
    g = LoopGuard()
    g.check("t", {"a": 1, "b": 2})
    g.check("t", {"b": 2, "a": 1})
    assert g.check("t", {"a": 1, "b": 2}).action == "warn"


def test_different_arguments_never_trigger():
    g = LoopGuard()
    assert all(g.check("web_search", {"q": f"query {i}"}).action == "ok" for i in range(6))


def test_ping_pong_warns_first_then_blocks():
    g = LoopGuard()
    seq = []
    for i in range(10):
        seq.append(g.check("A" if i % 2 == 0 else "B", {"n": i}).action)
    assert "warn" in seq and seq.index("warn") >= 3
    assert "block" in seq and seq.index("block") > seq.index("warn")


def test_varied_tools_do_not_trigger():
    g = LoopGuard()
    for i, t in enumerate(["a", "b", "c", "d", "e", "f", "g"]):
        assert g.check(t, {"i": i}).action == "ok"


def test_budget_and_polling_tools_get_more():
    g = LoopGuard(Config(tool_budget=3, poll_budget=6))
    acts = [g.check("lookup", {"i": i}).action for i in range(5)]
    assert acts[:3] == ["ok"] * 3 and acts[3] == "warn" and acts[4] == "block"
    p = LoopGuard(Config(tool_budget=3, poll_budget=6))
    assert all(p.check("system_status", {"i": i}).action == "ok" for i in range(6))


def test_fails_open_on_internal_error(monkeypatch):
    g = LoopGuard()
    monkeypatch.setattr(g, "_check", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    assert g.check("x", {}).action == "ok"


def test_per_request_isolation_and_disable(monkeypatch):
    t1 = loop_guard.begin()
    for _ in range(3):
        loop_guard.check("t", {})
    g1 = loop_guard.current()
    loop_guard.end(t1)
    t2 = loop_guard.begin()
    assert loop_guard.current() is not g1 and loop_guard.check("t", {}).action == "ok"
    loop_guard.end(t2)
    monkeypatch.setenv("LOOPGUARD_ENABLED", "0")
    t3 = loop_guard.begin()
    assert loop_guard.current() is None and loop_guard.check("t", {}).action == "ok"
    loop_guard.end(t3)


class _Scripted:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = 0

    async def stream(self, req):
        self.calls += 1
        yield self.replies.pop(0) if self.replies else "done"
        yield Usage(provider="fake", model="fake")


def _call(tool, **args):
    return "<tool>" + json.dumps({"name": tool, "args": args}) + "</tool>"


async def _run(router):
    return [ev async for ev in jasper_tools.stream_with_tools(router, "sys", [{"role": "user", "content": "go"}], "standard", agent="jasper")]


async def test_model_that_repeats_the_same_call_is_stopped_with_a_reason(monkeypatch):
    ran = []

    async def fake_run_tool(name, args, slug):
        ran.append(name)
        return "no result"

    monkeypatch.setattr(jasper_tools, "run_tool", fake_run_tool)
    router = _Scripted(*[_call("list_org")] * 10)
    evs = await _run(router)
    text = "".join(e.get("delta", "") for e in evs)
    assert "I stopped because" in text
    assert len(ran) == 2, "3rd identical call is warned (not run), 4th is blocked"
    assert router.calls <= 4


async def test_normal_multi_tool_turn_is_unchanged(monkeypatch):
    async def fake_run_tool(name, args, slug):
        return "ok"

    monkeypatch.setattr(jasper_tools, "run_tool", fake_run_tool)
    router = _Scripted(_call("list_org"), _call("find_bot", name="x"), _call("list_skills"), "All done.")
    evs = await _run(router)
    assert "".join(e.get("delta", "") for e in evs).endswith("All done.")
    assert not any("stopped" in str(e) for e in evs)


async def test_disabled_guard_restores_old_behaviour(monkeypatch):
    monkeypatch.setenv("LOOPGUARD_ENABLED", "0")
    ran = []

    async def fake_run_tool(name, args, slug):
        ran.append(name)
        return "no result"

    monkeypatch.setattr(jasper_tools, "run_tool", fake_run_tool)
    await _run(_Scripted(*[_call("list_org")] * 10))
    assert len(ran) == jasper_tools.MAX_ROUNDS
