"""The Rust gate's parity fixture still says what this Python gate does.

clients/brain/gate/tests/fixtures/gate_cases.json holds the Python gate's
verdicts for every rule-layer input of the test suite and more; the Rust gate
(clients/brain/gate/tests/parity.rs) must give the same ones. This test runs
each case through the Python gate again, so a change to the Python rules
fails here until the fixture is regenerated (dev repo: `make
parity-fixtures`). A Python gate fix need not wait for the Rust port: after
regenerating, `make test-gate-parity` prints each case where Python is now
stricter; list them in clients/brain/gate/tests/pending_rust.json with the
PR number, and they leave the list when the Rust gate follows. The code point sweeps depend on
the Unicode tables, so each code point is checked when this Python reads it
the way the fixture's Python (3.13, the brain the DMG ships) did.
"""

from __future__ import annotations

import pytest
import json
import re
from functools import lru_cache
from pathlib import Path

from tests.hands_testkit import as_brain_host

from hands import selftest
from hands.commands import Command
from hands.safety import gate as g

ROOT = Path(__file__).resolve().parent
FIXTURE = ROOT / "hands_fixtures/gate_cases.json.gz"
PATTERNS = ROOT / "clients/brain/gate/src/pypatterns.rs"
REGENERATE = (
    "regenerate the fixture (dev repo: make parity-fixtures), then make test-gate-parity and list"
    " the cases where Python is now stricter in clients/brain/gate/tests/pending_rust.json"
)


@lru_cache(maxsize=1)
def fixture() -> dict:
    return json.loads(__import__("gzip").decompress(FIXTURE.read_bytes()))


def _gate(platform: str, gate_held: list[str], mode: str) -> g.SafetyGate:
    gate = g.SafetyGate(platform=platform, mode=mode)
    gate.held = set(gate_held)
    return gate


def _command(c: dict) -> Command:
    return Command(c["verb"], {k: v for k, v in c.items() if k != "verb"}, raw="")


@pytest.mark.skipif(not selftest.ok(), reason="this Python's regex engine is broken for the gate (see hands/selftest.py)")
def test_every_text_gets_the_same_deny_verdicts():
    bad = []
    for case in fixture()["texts"]:
        text, flags = case[0], case[1]
        n = g.normalize_for_deny(text)
        want_n = case[2] if len(case) > 2 else text
        got = int(bool(g.DENY_TEXT.search(n))) | int(g.windows_deny(text)) << 1 | int(g.windows_asks(text)) << 2
        if n != want_n or got != flags:
            bad.append((text, flags, got))
    assert not bad, f"{len(bad)} texts changed verdict; {REGENERATE}: {bad[:5]}"
    assert len(fixture()["texts"]) > 5_000


@pytest.mark.skipif(not selftest.ok(), reason="this Python's regex engine is broken for the gate (see hands/selftest.py)")
def test_every_rule_case_gets_the_same_verdict(monkeypatch):
    # The rule layer reads parsed commands only, so the brain's own OS does
    # not change a verdict; each gate is still built under a matching host.
    bad = []
    for c in sorted(fixture()["cases"], key=lambda c: c["p"]):
        p, gh, cmd, h = c["p"], c.get("g", []), c["c"], c.get("h", [])
        as_brain_host(monkeypatch, p)
        v = _gate(p, gh, "mutating").rule_check(_command(cmd), list(h))
        got = None if v is None else [v.action, v.reason]
        r = int(_gate(p, gh, "mutating").needs_risk_check(_command(cmd), list(h)))
        o = int(_gate(p, gh, "off").needs_risk_check(_command(cmd), list(h)))
        x = _confirmations_off(p, gh, cmd, h)
        if [got, r, o, x] != [c["v"], c["r"], c["o"], c.get("x")]:
            bad.append((c, got, r, o, x))
    assert not bad, f"{len(bad)} cases changed; {REGENERATE}: {bad[:5]}"
    assert sum("x" in c for c in fixture()["cases"]) > 300, "the quit and close cases are missing"


OFF_REASON = "risk 0.90 >= 0.5"  # the generator's confirm verdict


def _confirmations_off(p: str, gate_held: list[str], cmd: dict, held: list[str]) -> str | None:
    """A confirm with confirmations off: the reason when it still asks (a
    quit or close shortcut), None when it runs."""
    gate = g.SafetyGate(platform=p, confirmations=False)
    gate.held = set(gate_held) | set(held)
    v = gate.ordered_verdict(_command(cmd), g.Verdict("confirm", OFF_REASON))
    if v.action == "allow" and v.reason == OFF_REASON + " (confirmations off)":
        return None
    return v.reason if v.action == "confirm" else f"{v.action}: {v.reason}"



def _rust_raw(name: str) -> str:
    src = PATTERNS.read_text(encoding="utf-8")
    m = re.search(rf'pub const {name}: &str = r(#+)"(.*?)"\1;', src, re.S)
    assert m, name
    return m.group(2)


def _rust_str(s: str) -> str:
    """A Rust string literal: printable ASCII as is, anything else escaped.
    Same encoding as the fixture generator, kept here so the test runs in a
    tree without scripts/parity/."""
    out = []
    for ch in s:
        if ch in '\\"':
            out.append("\\" + ch)
        elif " " <= ch <= "~":
            out.append(ch)
        else:
            out.append(f"\\u{{{ord(ch):x}}}")
    return '"' + "".join(out) + '"'



def _members(ranges) -> set[int]:
    return {cp for a, b in ranges for cp in range(a, b + 1)}


@pytest.mark.skipif(not selftest.ok(), reason="this Python's regex engine is broken for the gate (see hands/selftest.py)")
def test_code_point_sweeps_are_unchanged():
    """Every sweep, on any Python: a code point is compared only when this
    Python reads it the way the fixture's Python did (word and space
    characters, the case folding of every letter), since the Unicode tables differ between
    Python versions."""
    f = fixture()
    assert len(f["sweeps"]) >= 39 and len(f["fold"]) >= 27
    word, space = _members(f["classes"]["word"]), _members(f["classes"]["space"])
    folds = {pat: (re.compile(pat, re.I), _members(r)) for pat, r in f["fold"].items()}

    def same_tables(cp: int) -> bool:
        ch = chr(cp)
        if bool(re.fullmatch(r"\w", ch)) != (cp in word) or bool(re.fullmatch(r"\s", ch)) != (cp in space):
            return False
        return all(bool(rx.fullmatch(ch)) == (cp in members) for rx, members in folds.values())

    cps = [cp for a, b in f["domain"] for cp in range(a, b + 1)]
    checked = [(i, cp) for i, cp in enumerate(cps) if same_tables(cp)]
    assert len(checked) > 0.95 * len(cps), "this Python reads too many code points differently"
    for s in f["sweeps"]:
        want = s["deny"]
        for i, cp in checked:
            t = s["template"].replace("{}", chr(cp))
            hit = g.windows_deny(t) if s["windows"] else g.DENY_TEXT.search(g.normalize_for_deny(t))
            assert bool(hit) == bool(int(want[i // 4], 16) >> (i % 4) & 1), (s["template"], hex(cp))


@pytest.mark.skipif(not selftest.ok(), reason="this Python's regex engine is broken for the gate (see hands/selftest.py)")
def test_probes_and_fuzz_get_the_same_verdicts():
    f = fixture()
    assert len(f["probes"]) >= 30 and len(f["fuzz"]["cases"]) >= 5_000
    for case in f["probes"] + f["fuzz"]["cases"]:
        text, flags = case[0], case[1]
        n = g.normalize_for_deny(text)
        got = int(bool(g.DENY_TEXT.search(n))) | int(g.windows_deny(text)) << 1 | int(g.windows_asks(text)) << 2
        assert (n, got) == (case[2] if len(case) > 2 else text, flags), text
