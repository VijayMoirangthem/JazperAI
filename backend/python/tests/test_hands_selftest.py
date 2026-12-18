"""The gate's regex-engine self-test: it must notice a broken engine (Python 3.11.0) and pass on a good one."""
import sys

from hands import selftest


def test_selftest_reports_exactly_what_is_wrong_or_nothing():
    p = selftest.problems()
    assert (p == []) == selftest.ok() and (selftest.explain() == "") == selftest.ok()
    if not selftest.ok():
        assert "Python 3.12" in selftest.explain()


def test_selftest_passes_on_python_3_12_or_later():
    if sys.version_info >= (3, 12):
        assert selftest.ok(), selftest.problems()


def test_selftest_catches_a_weaker_gate(monkeypatch):
    from hands.safety import gate as g
    monkeypatch.setattr(g, "windows_deny", lambda t: False)
    monkeypatch.setattr(g, "windows_asks", lambda t: False)
    monkeypatch.setattr(g, "DENY_TEXT", type("N", (), {"search": staticmethod(lambda t: None)})())
    assert not selftest.ok() and "not denied" in selftest.explain()
