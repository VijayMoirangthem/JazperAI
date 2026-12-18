"""The deny check is never laxer than main's reading of $'...' before #340
(review). normalize_for_deny keeps that reading (ansi_c_strings_v1)
first among its readings; this checks the joined result still denies every
text the old pipeline (normalize_for_deny_v1) denies, over the parity
fixture's texts, probes and fuzz. clients/brain/gate/tests/parity.rs runs the
same check on the Rust gate.
"""

import pytest
import json
from pathlib import Path

from hands import selftest
from hands.safety.gate import (
    DENY_TEXT,
    normalize_for_deny,
    normalize_for_deny_v1,
    prose_start,
    windows_asks,
    windows_deny,
    windows_deny_v1,
)

FIXTURE = Path(__file__).resolve().parent / "hands_fixtures/gate_cases.json.gz"


def test_the_deny_check_is_never_laxer_than_mains_reading():
    fx = json.loads(__import__("gzip").decompress(FIXTURE.read_bytes()))
    corpus = {t[0] for k in ("texts", "probes") for t in fx[k]} | {t[0] for t in fx["fuzz"]["cases"]}
    assert len(corpus) > 20_000
    laxer = [
        t
        for t in sorted(corpus)
        if DENY_TEXT.search(normalize_for_deny_v1(t)) and not DENY_TEXT.search(normalize_for_deny(t))
    ]
    assert not laxer, laxer[:20]


def test_mains_reading_is_kept_as_it_was():
    # main's reading decodes only \xHH and octal in a body of word characters,
    # ".", "/" and "-", and cuts at a NUL.
    assert normalize_for_deny_v1("$'\\x73'udo $'\\163h' su$'\\0x'do $'a b'") == "sudo sh sudo $'a b'"
    assert normalize_for_deny("$'\\x73'udo ls").startswith("sudo ls")


@pytest.mark.skipif(not selftest.ok(), reason="this Python's regex engine is broken for the gate (see hands/selftest.py)")
def test_prose_start_is_narrow():
    """Each shape here is denied on main (start anywhere) and must stay
    denied: the never-laxer check excuses prose_start by construction, so
    this list is the real guard on it."""
    assert prose_start("Please start rm work on the branch")
    assert prose_start("I\u2003will\u2003start\u2003del\u2003work\u200d")
    assert prose_start("C\u0399ALL START DISKPART")  # not cmd's call
    for t in [
        "call start diskpart",
        "for /l %i in (1,1,1) do start shutdown /s",
        "@start shutdown /s /t 0",
        "if exist x start taskkill",
        "start del C:\\x",
        "x; start rd /s /q C:\\x",
        "start start del /s /q C:\\x",
        "start /b start shutdown /s /t 0",
        "return start shutdown /s /t 0",
        "@ start shutdown /s /t 0",
        ". start shutdown /s /t 0",
        ">nul start shutdown /s /t 0",
        "Set-MpPreference -DisableRealtimeMonitoring 2",
        "Set-MpPreference -DisableRealtimeMonitoring $x",
        "Set-MpPreference -DisableRealtimeMonitoring ([bool]1)",
        "Set-MpPreference -DisableRealtimeMonitoring 01",
        # cmd skips a leading , ; or = ; Git Bash keywords and wrappers.
        ", start shutdown /s /t 0",
        ", start powershell -enc SQBFAFgA",
        "Please start the build.\n,start shutdown /s /t 0",
        "then start shutdown /s /t 0",
        "elif start shutdown /s /t 0",
        "! start shutdown /s /t 0",
        "time start shutdown /s /t 0",
        "exec start shutdown /s /t 0",
        "nohup start shutdown /s /t 0",
        "env start shutdown /s /t 0",
        "command start shutdown /s /t 0",
        "winpty start shutdown /s /t 0",
    ]:
        assert not prose_start(t), t
        assert windows_deny(t), t


def test_the_windows_check_is_never_laxer_than_mains_except_reviewed():
    """windows_deny denies every text main's pattern (WINDOWS_DENY_TEXT_V1)
    denies, except a Defender change that now asks (windows_asks) and start
    inside a sentence (prose_start)."""
    fx = json.loads(__import__("gzip").decompress(FIXTURE.read_bytes()))
    corpus = {t[0] for k in ("texts", "probes") for t in fx[k]} | {t[0] for t in fx["fuzz"]["cases"]}
    laxer = [
        t
        for t in sorted(corpus)
        if windows_deny_v1(t) and not windows_deny(t) and not windows_asks(t) and not prose_start(t)
    ]
    assert not laxer, laxer[:20]
