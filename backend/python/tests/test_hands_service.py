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
