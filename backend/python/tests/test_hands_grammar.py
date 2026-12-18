"""F1: every grammar line Freefall documents parses; hostile lines are refused fast."""
import time

import pytest

from hands.commands import Command, LineParser, Rejected, parse_line

GOOD = [
    "move 10 20", "click 5 6", "click 5 6 right x2", "double 1 2", "drag 1 2 3 4", "scroll 100 100 0 300", 'type "hello"', "press ctrl+l",
    "press return", "hold control", "release control", "hold mouse left", "release mouse", "wait 500", "inspect 0 0 100 100", 'say "ok"',
    'done "finished"', 'note "remember this"', 'task add "buy milk"',
]


@pytest.mark.parametrize("line", GOOD)
def test_documented_lines_parse(line):
    p = parse_line(line)
    assert isinstance(p, Command), (line, p)


@pytest.mark.parametrize("line", ["", "   ", "rm -rf /", "click", "click a b", "click -5 3", "wait", "type", "press", "delete everything", "```"])
def test_junk_is_rejected_or_ignored(line):
    p = parse_line(line)
    assert p is None or isinstance(p, Rejected)


def test_hostile_lines_are_bounded_in_time():
    nasty = ['type "' + "\\" * 50000, "click " + "9" * 100000, 'type "' + 'a' * 200000 + '"', "press " + "+".join(["ctrl"] * 5000), 'say "' + '\x00' * 10000 + '"',
             "scroll " + " ".join(["1"] * 20000)]
    t0 = time.perf_counter()
    for line in nasty:
        p = parse_line(line)
        assert p is None or isinstance(p, (Rejected, Command))
    assert time.perf_counter() - t0 < 2.0


def test_stream_parser_runs_each_line_once_as_it_completes():
    lp = LineParser()
    out = lp.feed("click 1 2\nty")
    assert [type(x).__name__ for x in out] == ["Command"]
    out += lp.feed('pe "hi"\nwait 5')
    out += lp.flush()
    assert [getattr(x, "verb", None) for x in out] == ["click", "type", "wait"]


def test_out_of_frame_clicks_are_refused_when_bounds_known():
    p = parse_line("click 5000 5000", width=1280, height=720)
    assert isinstance(p, Rejected)
