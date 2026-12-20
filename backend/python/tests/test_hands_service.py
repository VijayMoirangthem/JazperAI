"""Who may start a Hands run, and what happens around it (approvals, limits, consent, taint), with the real run replaced by a fake screen."""
import asyncio
import sys

import pytest
from hands import service, winfocus
from hands.act.quartz import DryRunBackend
from hands.decide.fake import FakeDecider
from hands.providers.fake import FakeProvider
from hands.session import HandsRun, Limits
from hands.types import DisplayGeometry
from PIL import Image


class Screen:
    name = "fake"

    def grab(self, display, max_edge):
        return Image.new("RGB", (200, 120), (30, 60, 90))


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "DIR", tmp_path)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(service, "_selftest_ok", True)
    monkeypatch.setattr(service, "_current", None)
    monkeypatch.setattr(service, "_last", None)
    monkeypatch.setattr(service, "_pending", None)
    monkeypatch.setattr(service, "_pending_task", None)
    monkeypatch.setattr(service, "_tainted", lambda: False)
    approvals, audits = [], []

    async def approve(action, summary, requester, ttl):
        approvals.append((action, summary, requester))
        return True

    async def audit(topic, payload):
        audits.append((topic, payload))

    async def push(*a):
        pass

    def make(task, s, confirm):
        return HandsRun(task, provider=FakeProvider(script='click 50 50\ndone "ok"\n'), decider=FakeDecider({"step_done": 0.95}), capture_backend=Screen(),
                        display=DisplayGeometry(1, 0, 0, 200, 120, scale=1), input_backend=DryRunBackend(), confirm=confirm, runs_dir=tmp_path / "runs",
                        limits=Limits(max_seconds=20), live=True, monitor=False, use_uia=False, foreground=lambda: winfocus.Foreground("Notepad", "notepad.exe"))

    monkeypatch.setattr(service, "_approve", approve)
    monkeypatch.setattr(service, "_audit", audit)
    monkeypatch.setattr(service, "_push", push)
    monkeypatch.setattr(service, "_make_run", make)
    return type("E", (), {"approvals": approvals, "audits": audits, "dir": tmp_path})


async def test_stop_withdraws_a_start_that_waits_for_approval(env, monkeypatch):
    ready()
    gate = asyncio.Event()

    async def slow(*a):
        await gate.wait()
        return True
    monkeypatch.setattr(service, "_approve", slow)
    await service.start("x", source="phone")
    assert service.status()["pending"] and service.stop() is True
    await asyncio.sleep(0.05)
    assert service.status()["pending"] is None and service.current() is None and service._last["status"] == "cancelled"


def ready():
    service.configure(enabled=True, vision_model="groq:vision-x")
    service.consent("groq")


async def refused(code, task="open notepad", source="desktop"):
    with pytest.raises(service.HandsRefused) as e:
        await service.start(task, source=source)
    assert e.value.code == code


async def test_off_by_default_and_every_step_is_required(env):
    await refused("off")
    service.configure(enabled=True)
    await refused("no_model")
    service.configure(vision_model="groq:vision-x")
    await refused("no_consent")
    service.consent("groq")
    await refused("empty", task="  ")
    await refused("too_long", task="x" * 1001)
    assert env.approvals == []                      # nothing was ever approved or started


async def test_a_good_start_needs_a_tier3_approval_and_is_audited(env):
    ready()
    snap = await service.start("write hello", source="desktop")
    assert snap["state"] == "awaiting_approval" and service.status()["pending"]
    await service._pending_task
    assert env.approvals[0][0] == "computer.control" and "groq" in env.approvals[0][1]
    run = service._current
    await asyncio.wait_for(run.wait(), 30)
    await asyncio.sleep(0.1)
    assert run.state == "done" and service.runs_today() == 1
    assert [t for t, _ in env.audits][:1] == ["hands-start"] and "hands-end" in [t for t, _ in env.audits]
    assert snap["task"] == "write hello"


async def test_denied_approval_starts_nothing(env, monkeypatch):
    ready()

    async def no(*a):
        return False
    monkeypatch.setattr(service, "_approve", no)
    await service.start("x", source="desktop")
    await service._pending_task
    assert service.current() is None and service.runs_today() == 0 and service._last["status"] == "not_approved"


async def test_a_tainted_turn_cannot_start_it(env, monkeypatch):
    ready()
    monkeypatch.setattr(service, "_tainted", lambda: True)
    await refused("tainted")
    assert env.approvals == []


async def test_phone_switch_and_daily_cap_and_busy(env):
    ready()
    service.configure(phone_start=False)
    await refused("phone_off", source="phone")
    service.configure(phone_start=True, daily_cap=5)
    await service.start("one", source="phone")
    await refused("busy")
    await asyncio.wait_for(service._pending_task, 30)
    run = service._current
    await asyncio.wait_for(run.wait(), 30)
    await asyncio.sleep(0.2)
    service.configure(daily_cap=1)
    await refused("daily_cap")


async def test_unavailable_when_the_regex_engine_is_unsafe(env, monkeypatch):
    ready()
    monkeypatch.setattr(service, "_selftest_ok", False)
    await refused("unavailable")
    assert service.status()["available"] is False


def test_settings_are_clamped_and_pins_checked(env):
    assert service.configure(daily_cap=10_000)["daily_cap"] == 100
    with pytest.raises(ValueError):
        service.configure(vision_model="no-colon")
    assert service.configure(never_titles=["Payroll", " ", "payroll"])["never_titles"] == ["payroll"]
    assert service.consent("Groq")["consented"] == ["groq"]
    assert service.consent("groq", False)["consented"] == []


def test_the_policy_and_never_lists_cover_both_actions():
    from core import hitl, standing_rules
    for a in ("computer.control", "computer.action"):
        assert hitl.tier_of(a) == 3 and a in standing_rules.NEVER


async def test_run_history_and_boundary_flow(env):
    ready()
    await service.start("write hello", source="desktop")
    await asyncio.wait_for(service._pending_task, 30)
    await asyncio.wait_for(service._current.wait(), 30)
    rows = service.runs()
    assert rows and rows[0]["result"].startswith("done") and "write hello" not in str(rows)
    from core import data_boundaries
    on = data_boundaries.build({"hands": {"enabled": True, "provider": "groq", "consented": True}})
    off = data_boundaries.build({"hands": {"enabled": False, "provider": "", "consented": False}})
    f = lambda rep: next(r for r in rep["flows"] if r["id"] == "hands_screen")  # noqa: E731
    assert f(on)["status"] == "active" and f(on)["risk"] == "warn" and f(off)["status"] == "off"


async def test_the_risk_model_may_not_use_an_unconsented_provider(env):
    ready()
    service.configure(decider_model="openai:gpt-x")
    await refused("no_consent")
    service.consent("openai")
    await service.start("x", source="desktop")
    await service._pending_task


def test_readiness_names_what_is_missing_and_how_to_fix_it(env):
    ids = {i["id"]: i for i in service.readiness()}
    assert [k for k, v in ids.items() if not v["ok"]] == ["enabled", "model", "consent", "tested"] and all(v["fix"] for v in ids.values())
    ready()
    service._save_test({"pin": "groq:vision-x", "verdict": "good"})
    assert all(i["ok"] for i in service.readiness())
    service._save_test({"pin": "groq:vision-x", "verdict": "not good enough: the click went outside the button"})
    assert not next(i for i in service.readiness() if i["id"] == "tested")["ok"]


def test_the_model_trial_judges_where_the_click_landed():
    from hands import modeltest
    assert modeltest.judge((1000, 600))["hit"] is True
    assert modeltest.judge((850, 600))["landed"] == "on Cancel"
    far = modeltest.judge((100, 100))
    assert far["hit"] is False and far["miss_px"] > 800
    assert modeltest.judge(None)["landed"] == "no click"


async def test_the_model_trial_runs_the_real_loop_on_a_made_up_window(env):
    from hands import modeltest

    class Router:
        async def stream_pinned(self, req):
            import json
            assert req.pin == "groq:vision-x"
            if "Evaluate each question" in req.system:          # the decider (risk check, did-it-finish check)
                last = req.messages[-1]["content"]
                last = last[0]["text"] if isinstance(last, list) else last          # a picture may ride along with the question
                qs = json.loads(last)["questions"]
                yield json.dumps({"answers": [{"name": q["name"], "type": q["type"], **({"probability": 0.95} if q["type"] == "predicate" else {"score": 0})} for q in qs]})
                return
            assert any(isinstance(m["content"], list) for m in req.messages), "the made-up picture must be attached"
            yield 'click 1060 615\ndone "clicked Save"\n'
    res = await modeltest.test_model("groq:vision-x", router=Router(), seconds=30)
    assert res["hit"] is True and res["verdict"] in ("good", "accurate but slow")


async def test_only_one_trial_at_a_time_and_a_bad_pin_is_refused(env):
    with pytest.raises(service.HandsRefused):
        await service.test_model("nocolon")
    service._testing = True
    try:
        with pytest.raises(service.HandsRefused):
            await service.test_model("groq:x")
    finally:
        service._testing = False


def _target(text):
    f = __import__("agents.fastpaths", fromlist=["x"]).match("jasper", text)
    return f().ag_code.co_name if f else None


def test_chat_fastpath_routes_pc_requests_without_the_model():
    for t in ("open Notepad", "write hello in notepad on my pc"):
        assert _target(t) == "_pc"
    assert _target("open chrome , and then book my show and then search for avengers dooms day") == "_web_start"   # browsing goals go to the web agent
    assert _target("stop the pc task") == "_pc_stop"
    for t in ("show me the latest drive files", "search my email for avengers", "what is chrome"):
        assert _target(t) != "_pc"


def test_pc_status_line_is_truthful():
    from agents.fastpaths import _hands_line
    assert "No PC task" in _hands_line(None, None)
    assert "not approved" in _hands_line(None, {"status": "not_approved", "summary": "You did not approve it.", "task": "x"}).lower() or "not started" in _hands_line(None, {"status": "not_approved", "summary": "s", "task": "x"}).lower()
    assert "could not confirm" in _hands_line(None, {"status": "unverified", "summary": "", "task": "x"})
    assert _hands_line({"state": "stopped", "status": "stopped", "summary": "stopped from chat", "task": "x"}, None).startswith("It did not finish")
    assert _target("status?") in (None, "_pc_status") and _target("what is chrome") != "_pc"


def test_recipes_cover_everyday_tasks_without_a_model():
    from hands.recipes import plan
    steps, unknown = plan("open chrome , and then book my show and then search for avengers dooms day")
    assert ("open", "chrome") in steps and any("google.com/search?q=avengers" in t for _, t in steps) and any("bookmyshow" in t for _, t in steps)
    assert unknown == []
    assert plan("write a poem in notepad") == ([], ["write a poem in notepad"])
    assert plan("play arijit singh on youtube")[0][0][1].startswith("https://www.youtube.com/results?search_query=arijit")
