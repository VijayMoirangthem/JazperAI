"""A whole Hands run with a fake screen, a scripted model and recorded (not posted) input."""
import asyncio

import pytest
from hands import winfocus
from hands.act.quartz import DryRunBackend
from hands.decide.fake import FakeDecider
from hands.providers.fake import FakeProvider
from hands.session import HandsRun, Limits
from hands.types import DisplayGeometry
from PIL import Image


class FakeScreen:
    name = "fake"

    def __init__(self):
        self.n = 0

    def grab(self, display, max_edge):
        self.n += 1
        return Image.new("RGB", (320, 200), (self.n * 7 % 255, 40, 90))


DISPLAY = DisplayGeometry(1, 0, 0, 320, 200, scale=1)
OK_WINDOW = lambda: winfocus.Foreground(title="Notepad", process="notepad.exe")  # noqa: E731


def make(script, tmp_path, *, confirm=None, foreground=OK_WINDOW, limits=None, decider=None):
    return HandsRun("write hello", provider=FakeProvider(script=script), decider=decider or FakeDecider({"step_done": 0.95}),
                    capture_backend=FakeScreen(), display=DISPLAY, input_backend=DryRunBackend(), confirm=confirm, runs_dir=tmp_path / "runs",
                    limits=limits or Limits(max_seconds=20), live=True, monitor=False, use_uia=False, foreground=foreground)


@pytest.mark.asyncio
async def test_a_run_finishes_and_logs_without_frames(tmp_path):
    run = make('move 100 100\nclick 100 100\ntype "hello"\ndone "wrote hello"\n', tmp_path)
    run.start()
    await asyncio.wait_for(run.wait(), 30)
    assert run.state == "done" and run.finished
    assert run.thumbnail() is None                         # frames are dropped when the run ends
    log = next((tmp_path / "runs").glob("*.jsonl")).read_text(encoding="utf-8")
    assert "hands_start" in log and "hands_result" in log and "base64" not in log


@pytest.mark.asyncio
async def test_stop_ends_the_run(tmp_path):
    run = make("wait 400\n" * 30, tmp_path)
    run.start()
    await asyncio.sleep(0.8)
    run.stop("test stop")
    await asyncio.wait_for(run.wait(), 30)
    assert run.state == "stopped" or run.status == "stopped"


@pytest.mark.asyncio
async def test_a_sensitive_window_stops_input(tmp_path):
    bank = lambda: winfocus.Foreground(title="Sign in - 1Password", process="1password.exe")  # noqa: E731
    run = make('click 100 100\ndone "x"\n', tmp_path, foreground=bank, limits=Limits(max_seconds=20))
    run.brain_cfg_frames_held = True
    run.start()
    await asyncio.sleep(1.0)
    assert not run.brain.executor._inner.backend.posted if run.brain else True
    run.stop("test end")
    await asyncio.wait_for(run.wait(), 40)
    assert run.actions == 0


@pytest.mark.asyncio
async def test_action_limit_stops_the_run(tmp_path):
    run = make("click 10 10\nclick 20 20\nclick 30 30\nclick 40 40\n", tmp_path, limits=Limits(max_actions=2, max_seconds=20))
    run.start()
    await asyncio.wait_for(run.wait(), 40)
    assert run.actions <= 2
    assert run.state in ("stopped", "done", "failed")


@pytest.mark.asyncio
async def test_confirm_callback_failure_means_no(tmp_path):
    async def boom(cmd, verdict):
        raise RuntimeError("phone offline")
    run = make('press alt+f4\ndone "x"\n', tmp_path, confirm=boom)
    run.start()
    await asyncio.wait_for(run.wait(), 40)
    assert run.actions == 0


@pytest.mark.asyncio
async def test_an_instant_request_never_calls_the_model(tmp_path):
    run = make("this must not be read", tmp_path)
    run.task = "scroll down"
    run.start()
    await asyncio.wait_for(run.wait(), 30)
    assert run.state == "done" and run._provider.calls == [] and run.turns == 0
    assert run.actions >= 1


def test_the_opener_only_takes_vetted_names_and_links(monkeypatch):
    from hands.act import opener
    assert opener.resolve("Notepad") == ("notepad", "Notepad")
    assert opener.resolve("https://example.com/a?b=1")[0].startswith("https://example.com")
    for bad in ("C:\\Windows\\System32\\cmd.exe", "cmd /c calc", "a/b", "file:///c:/x", "x" * 80, ""):
        with pytest.raises(opener.OpenError):
            opener.resolve(bad)
    seen = []
    monkeypatch.setattr(opener.sys, "platform", "win32")
    monkeypatch.setattr(opener.os, "startfile", lambda t: seen.append(t), raising=False)
    assert opener.open_target("Calculator") == "Calculator" and seen == ["calc"]


@pytest.mark.asyncio
async def test_app_notes_follow_the_front_app(tmp_path):
    from hands.app_notes import AppNotes
    notes = AppNotes(tmp_path / "n.json")
    notes.add("notepad", "always save with ctrl+s")
    run = make('done "x"\n', tmp_path)
    run._app_notes = notes
    run.start()
    await asyncio.wait_for(run.wait(), 30)
    assert run.state == "done"
    msgs = run._provider.calls[0]
    assert "always save with ctrl+s" in str(msgs)


def test_uia_roles_match_what_the_gate_knows():
    from hands.act import uia
    from hands.safety import gate
    assert uia.describe(50004, "Search  box", False) == {"role": "field", "title": "Search box"}
    assert uia.describe(50030, "Text editor", False)["role"] == "document"
    assert uia.describe(50004, "Password", True)["role"] == "password field"       # never a role the gate treats as plain text
    assert uia.describe(1, "x", False) is None
    assert {"field", "document", "combobox"} <= set(gate.TEXT_INPUT_ROLES)


def test_the_brain_trusts_a_focus_reading_only_if_newer_than_the_last_focus_move():
    import time

    from hands.act.uia import FocusReader
    from hands.session import HandsBrain
    r = FocusReader()
    r.element, r.read_at = {"role": "field", "title": "Name"}, time.monotonic()
    b = HandsBrain.__new__(HandsBrain)
    b.focus_reader, b._focus_moved_t = r, 0.0
    assert b.client_focus() is None or b.client_focus()["role"] == "field"
    b._focus_moved_t = time.monotonic() + 5            # a line moved focus after the reading: the reading is old
    assert b.client_focus() is None
    b.focus_reader = None
    assert b.client_focus() is None
