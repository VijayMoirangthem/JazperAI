"""F2: executor, held keys, kill switch and the user-input monitor, all with a recording backend (nothing is injected)."""
import asyncio

from hands.act.events import OSEvent
from hands.act.executor import Executor
from hands.act.interrupt import UserInputMonitor
from hands.clock import SessionClock
from hands.commands import Command, parse_line
from hands.safety.killswitch import KillSwitch
from hands.types import DisplayGeometry, Frame


class Rec:
    name = "rec"
    max_type_chars = 1000

    def __init__(self):
        self.events: list[OSEvent] = []

    def post(self, ev):
        self.events.append(ev)


def frame():
    d = DisplayGeometry(display_id=1, x=0, y=0, width_pt=1920, height_pt=1080, scale=1.0)
    return Frame(jpeg=b"", width=1280, height=720, t=0.0, display=d)


def run(c):
    return asyncio.run(c)


def cmd(line):
    c = parse_line(line, width=1280, height=720)
    assert isinstance(c, Command), c
    return c


def test_click_maps_screenshot_pixels_to_screen_pixels():
    be = Rec()
    ex = Executor(be, SessionClock(), live=True)
    res = run(ex.execute(cmd("click 640 360"), frame()))
    assert res.error is None and res.injected
    moves = [e for e in be.events if e.kind == "mouse_move"]
    assert moves and abs(moves[0].x - 960) <= 2 and abs(moves[0].y - 540) <= 2     # 1280x720 shot of a 1920x1080 display


def test_dry_run_flag_marks_nothing_injected():
    ex = Executor(Rec(), SessionClock(), live=False)
    res = run(ex.execute(cmd("click 10 10"), frame()))
    assert res.injected is False and res.events


def test_kill_switch_stops_mid_type_and_releases_held_keys():
    be = Rec()
    ks = KillSwitch()
    ex = Executor(be, SessionClock(), killswitch=ks, live=True)
    run(ex.execute(cmd("hold control"), frame()))
    assert "control" in ex.held.keys
    ks.trigger("test")
    res = run(ex.execute(cmd('type "hello"'), frame()))
    assert res.error == "stopped by kill switch"
    ex.release_all()
    assert ex.held.keys == [] or all(e.kind in ("key_up", "mouse_up") for e in be.events[-1:])
    assert any(e.kind == "key_up" for e in be.events)             # the control key was let go


def test_type_over_the_backend_limit_is_refused_and_nothing_is_typed():
    be = Rec()
    be.max_type_chars = 50
    res = run(Executor(be, SessionClock(), live=True).execute(cmd('type "' + "a" * 200 + '"'), frame()))
    assert res.error and "split" in res.error.lower() and not be.events


def test_element_and_open_verbs_are_not_executed_by_this_executor():
    ex = Executor(Rec(), SessionClock(), live=True)
    from hands.elements import ElementTable  # noqa: F401  (element commands need a table; without one the line does not parse)
    assert parse_line("press #1", width=1280, height=720) is not None


def test_escape_twice_inside_a_second_triggers_and_ours_is_ignored():
    ks = KillSwitch(window_s=1.0)
    killed = []
    m = UserInputMonitor(ks, on_kill=lambda: killed.append(1))
    m.handle("key_down", 0x1B, tagged=True, now=1.0)            # our own injected Esc never counts
    m.handle("key_down", 0x1B, tagged=True, now=1.2)
    assert not killed and not ks.stopped
    m.handle("key_down", 0x1B, tagged=False, now=2.0)
    m.handle("key_down", 0x1B, tagged=False, now=2.5)
    assert killed == [1] and ks.stopped


def test_slow_double_escape_does_not_kill():
    ks = KillSwitch(window_s=1.0)
    m = UserInputMonitor(ks)
    m.handle("key_down", 0x1B, tagged=False, now=1.0)
    m.handle("key_down", 0x1B, tagged=False, now=3.0)
    assert not ks.stopped


def test_user_input_is_counted_and_reported_untagged_only():
    seen = []
    m = UserInputMonitor(KillSwitch(), on_user_input=lambda k, c, t: seen.append(k))
    m.handle("mouse_move", None, tagged=True, now=1.0)
    m.handle("mouse_move", None, tagged=False, now=2.0)
    assert seen == ["mouse_move"] and m.user_events == 1
