"""Shared helpers for the Hands tests (adapted from Freefall's tests/brain_host.py and test_elements.py)."""
from __future__ import annotations

import sys
import types

from hands.elements import parse_table

SYS_PLATFORM = {"macos": "darwin", "windows": "win32", "linux": "linux"}
HOST: str | None = None
W, H = 128, 96

FIELD = dict(n=1, role="AXTextField", placeholder="Search", id="search-field", x=4, y=10, w=80, h=16)
SEARCH = dict(n=2, role="AXButton", title="Search", id="search-button", x=90, y=10, w=30, h=16)
SEND = dict(n=3, role="AXButton", title="Send", id="send-button", x=4, y=60, w=30, h=16)
RESULT = dict(n=4, role="AXStaticText", value="No search yet", id="result-label", x=4, y=34, w=80, h=14)


def as_brain_host(monkeypatch, platform: str) -> None:
    """Make key names and the OS read as on `platform`, whatever OS runs the tests."""
    import hands.act.keys as keys
    import hands.platforms as platforms

    name = SYS_PLATFORM[platform]
    monkeypatch.setattr(sys.modules[__name__], "HOST", platform)
    own = "windows" if name == "win32" else "macos"
    monkeypatch.setattr(keys, "sys", types.SimpleNamespace(platform=name))
    monkeypatch.setattr(platforms, "local_platform", lambda: own)
    try:
        import hands.brain.prompt as prompt
        monkeypatch.setattr(prompt, "local_platform", lambda: own)
    except ImportError:          # the prompt module arrives with the loop (F4)
        pass


def pinned() -> bool:
    import hands.act.keys as keys
    return keys.sys is not sys


def reads_windows_keys() -> bool:
    import hands.act.keys as keys
    return keys.sys.platform == "win32"


def payload(*els, table="t1", seq=17, size=(W, H)):
    return dict(table=table, frame_seq=seq, frame=list(size), elements=[dict(e) for e in els])


def table(*els, **kw):
    return parse_table(payload(*els, **kw))
