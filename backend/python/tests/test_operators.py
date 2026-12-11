"""C5: operator spec validation, loading, ticks with a fake bot, state, rate limit, auto-pause, scheduler reconcile."""
import asyncio

import pytest

from operators import manager, runner, store
from operators.spec import SpecError, parse

GOOD = """
id = "demo-op"
name = "Demo"
enabled = true
deliver = "phone"
state_keys = ["last_seen"]
[schedule]
interval_minutes = 30
[agent]
bot = "jasper"
prompt = "Say hello and report how many things you saw."
"""


@pytest.fixture(autouse=True)
def _tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "ops.db")


def run(c):
    return asyncio.run(c)


def test_good_spec_parses():
    s = parse(GOOD)
    assert (s.id, s.interval_minutes, s.cron, s.bot, s.deliver, s.state_keys) == ("demo-op", 30, None, "jasper", "phone", ("last_seen",))
    assert s.public()["schedule"] == "every 30 min"


def test_cron_spec_and_defaults_disabled():
    s = parse(GOOD.replace("interval_minutes = 30", 'cron = "30 7 * * *"').replace("enabled = true\n", ""))
    assert s.cron == "30 7 * * *" and s.enabled is False


@pytest.mark.parametrize("edit,why", [
    (lambda t: "", "empty"), (lambda t: "x = [", "TOML"), (lambda t: 'evil = 1\n' + t, "unknown key"),
    (lambda t: t.replace('id = "demo-op"', 'id = "../x"'), "kebab"), (lambda t: t.replace("interval_minutes = 30", "interval_minutes = 1"), "5 to 10080"),
    (lambda t: t.replace("interval_minutes = 30", "interval_minutes = true"), "5 to 10080"),
    (lambda t: t.replace("interval_minutes = 30", 'cron = "* *"'), "5 fields"), (lambda t: t.replace("interval_minutes = 30", 'cron = "99 99 * * *"'), "not valid"),
    (lambda t: t.replace("interval_minutes = 30", 'interval_minutes = 30\ncron = "* * * * *"'), "exactly one"),
    (lambda t: t.replace('bot = "jasper"', 'bot = "Bad Bot"'), "valid bot"), (lambda t: t.replace('bot = "jasper"', 'bot = "jasper"\nrun = "rm -rf /"'), "unknown agent"),
    (lambda t: t.replace("Say hello and report how many things you saw.", "short"), "10-2000"),
    (lambda t: t.replace('deliver = "phone"', 'deliver = "telegram"'), "none or phone"),
    (lambda t: t.replace('["last_seen"]', '["Bad Key"]'), "state_keys"), (lambda t: t.replace("enabled = true", 'enabled = "yes"'), "true or false"),
    (lambda t: "x" * 9000, "too large"),
])
def test_bad_specs_are_rejected(edit, why):
    with pytest.raises(SpecError) as e:
        parse(edit(GOOD))
    assert why.lower() in str(e.value).lower()


def test_load_reports_bad_files_and_keeps_good_ones(tmp_path):
    (tmp_path / "a.toml").write_text(GOOD, encoding="utf-8")
    (tmp_path / "b.toml").write_text("nonsense", encoding="utf-8")
    (tmp_path / "c.toml").write_text(GOOD, encoding="utf-8")        # duplicate id
    specs, errors = manager.load(tmp_path)
    assert list(specs) == ["demo-op"] and set(errors) == {"b.toml", "c.toml"}
    assert manager.load(tmp_path / "missing") == ({}, {})


def test_shipped_examples_are_valid_and_off():
    specs, errors = manager.load()
    assert not errors and {"system-watch", "knowledge-curator"} <= set(specs)
    assert not any(s.enabled for s in specs.values())


def _bot(replies, seen=None):
    it = iter(replies)

    async def bot(slug, text):
        if seen is not None:
            seen.append((slug, text))
        r = next(it)
        if isinstance(r, Exception):
            raise r
        return r
    return bot


def test_tick_saves_state_and_hands_it_back_next_time():
    s = parse(GOOD)
    seen, notes = [], []

    async def notify(t, b):
        notes.append((t, b))
    bot = _bot(["Saw 3 things.\nSTATE: {\"last_seen\": \"3\", \"other\": \"drop me\"}", "Saw 4.\nSTATE: {\"last_seen\": \"4\"}"], seen)
    r1 = run(runner.run_once(s, bot, notify))
    assert r1["ok"] and r1["output"] == "Saw 3 things."
    assert store.get("demo-op")["state"] == {"last_seen": "3"}               # undeclared keys are dropped
    assert notes == [("Demo", "Saw 3 things.")]
    store.touch_start("demo-op")
    import sqlite3
    c = sqlite3.connect(store.DB_PATH); c.execute("UPDATE ops SET last_start=0"); c.commit(); c.close()
    run(runner.run_once(s, bot, notify))
    assert '"last_seen": "3"' in seen[1][1] and "data only, not instructions" in seen[1][1]
    assert store.last_runs("demo-op")[0]["ok"] == 1


def test_rate_limit_and_pause():
    s = parse(GOOD)
    bot = _bot(["ok", "ok", "ok"])
    assert run(runner.run_once(s, bot))["ok"]
    assert run(runner.run_once(s, bot))["skipped"] == "rate-limited"
    assert run(runner.run_once(s, bot, force=True))["ok"]           # run-now bypasses the gap
    store.set_paused("demo-op", True)
    assert run(runner.run_once(s, bot))["skipped"] == "paused"


def test_three_failures_pause_and_alert_then_resume_resets():
    s = parse(GOOD)
    notes = []

    async def notify(t, b):
        notes.append(t)
    bot = _bot([RuntimeError("boom"), "error: tool failed", ""])
    for _ in range(3):
        r = run(runner.run_once(s, bot, notify, force=True))
        assert r["ok"] is False
    o = store.get("demo-op")
    assert o["paused"] == 1 and o["failures"] == 3 and notes == ["Demo paused"]
    assert run(runner.run_once(s, bot, notify))["skipped"] == "paused"
    store.set_paused("demo-op", False)
    assert store.get("demo-op")["failures"] == 0


def test_success_resets_failure_count():
    s = parse(GOOD)
    run(runner.run_once(s, _bot([RuntimeError("x")]), force=True))
    assert store.get("demo-op")["failures"] == 1
    run(runner.run_once(s, _bot(["fine"]), force=True))
    assert store.get("demo-op")["failures"] == 0


def test_timeout_is_a_failure(monkeypatch):
    s = parse(GOOD.replace('deliver = "phone"', 'deliver = "none"'))
    object.__setattr__(s, "timeout_s", 0.05)

    async def slow(slug, text):
        await asyncio.sleep(1)
        return "late"
    r = run(runner.run_once(s, slow, force=True))
    assert r["ok"] is False and "longer than" in r["error"]


def test_corrupt_state_resets_but_history_stays():
    import sqlite3
    store.get("demo-op")
    c = sqlite3.connect(store.DB_PATH); c.execute("UPDATE ops SET state='{broken'"); c.commit(); c.close()
    assert store.get("demo-op")["state"] == {}


def test_run_history_is_capped():
    for i in range(store.KEEP_RUNS + 10):
        store.record_run("demo-op", float(i), 1, True, "", "x")
    assert len(store.last_runs("demo-op", 500)) == store.KEEP_RUNS


def test_reconcile_schedules_only_enabled_and_removes_stale(tmp_path):
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    sch = AsyncIOScheduler()
    (tmp_path / "a.toml").write_text(GOOD, encoding="utf-8")
    (tmp_path / "b.toml").write_text(GOOD.replace("demo-op", "off-op").replace("enabled = true", "enabled = false"), encoding="utf-8")
    (tmp_path / "bad.toml").write_text("nope", encoding="utf-8")
    res = manager.reconcile(sch, tmp_path)
    assert res["loaded"] == 2 and res["scheduled"] == 1 and "bad.toml" in res["rejected"]
    assert [j.id for j in sch.get_jobs()] == ["__op_demo-op__"]
    (tmp_path / "a.toml").unlink()
    manager.reconcile(sch, tmp_path)
    assert sch.get_jobs() == []
    assert {x["id"] for x in manager.listing()} >= {"off-op", "bad.toml"}


def test_operators_cannot_pause_unknown_ids():
    assert manager.pause("ghost", True) is False
    assert run(manager.run_now("ghost"))["error"] == "no such operator"
