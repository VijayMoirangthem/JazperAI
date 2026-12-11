"""B1 wiring: the chat fast path, the Jasper tool (untrusted output), the API and phone endpoints, the scheduler job."""
import json
import time

import pytest

from agents import fastpaths, jasper_tools
from core import untrusted
from knowledge import fast, pipeline, service
from knowledge.store import Store
from knowledge.types import Document


@pytest.fixture
def idx(tmp_path, monkeypatch):
    s = Store(tmp_path / "k.db")
    monkeypatch.setattr(service, "STORE", s)
    service.configure(enabled=True)
    pipeline.ingest(s, [
        Document(doc_id="gmail:1", source="gmail", kind="email", title="Offer letter", author="Kunal Sharma <kunal@a.com>", participants="kunal@a.com", ts=time.time() - 40 * 86400,
                 thread_id="t1", content="Please sign the offer letter and return it by the 30th."),
        Document(doc_id="drive:1", source="drive", kind="doc", title="Baeit budget", author="Meera", ts=time.time() - 10 * 86400, url="https://drive/x", content="Quarterly budget for the baeit project"),
    ])
    s.set_state("gmail", "last_run", time.time() - 120)
    s.set_state("drive", "last_run", time.time() - 120)
    return s


async def _collect(factory):
    return [e async for e in factory()]


@pytest.mark.parametrize("text", [
    "what did Kunal say about the offer letter",
    "emails about the offer letter",
    "which doc mentions the baeit budget",
    "offer letter ke baare mein mail dikhao",
    "search my mail for the offer letter regarding signature",
])
def test_content_questions_parse(text):
    assert fast.parse(text) is not None, text


@pytest.mark.parametrize("text", [
    "show my latest emails", "any unread mail about the offer", "emails from Kunal today", "send a mail about the offer letter", "tell me about recursion",
    "what is the capital of France", "delete the doc about budget", "hi jasper", "aaj ke mails dikhao", "check my inbox",
])
def test_live_state_actions_and_plain_chat_are_not_hijacked(text):
    assert fast.parse(text) is None, text


async def test_fast_path_answers_from_the_index(idx):
    f = fast.match("what did Kunal say about the offer letter")
    assert f is not None
    evs = await _collect(f)
    text = "".join(e.get("delta", "") for e in evs)
    assert "Offer letter" in text and "Kunal Sharma" in text and "min ago" in text and "full email from Kunal" in text
    assert any(e.get("tool", {}).get("name") == "knowledge" for e in evs)


async def test_fast_path_drive_and_hinglish_header(idx):
    evs = await _collect(fast.match("which doc mentions the baeit budget"))
    assert "Baeit budget" in "".join(e.get("delta", "") for e in evs)
    evs = await _collect(fast.match("offer letter ke baare mein mail dikhao"))
    assert "local mail/Drive index se" in "".join(e.get("delta", "") for e in evs)


def test_fast_path_falls_back_when_off_stale_empty_or_no_hits(idx):
    q = "emails about the offer letter"
    assert fast.match(q) is not None
    assert fast.match("emails about zzzqqq nothing") is None                 # no hits: live path / model
    idx.set_state("gmail", "last_run", time.time() - 7200)
    assert fast.match(q) is None                                              # stale
    idx.set_state("gmail", "last_run", time.time() - 60)
    idx.set_state("gmail", "last_error", "reauth")
    assert fast.match(q) is None                                              # Google must be reconnected: live path shows the card
    idx.set_state("gmail", "last_error", None)
    service.configure(enabled=False)
    assert fast.match(q) is None                                              # switched off


def test_fastpaths_match_uses_the_index_first_but_keeps_live_questions_live(idx, monkeypatch):
    assert fastpaths.match("jasper", "emails about the offer letter") is not None
    assert fast.match("show my latest emails") is None
    live = fastpaths.match("jasper", "show my latest emails")
    assert live is not None                                                   # the live Gmail path, unchanged
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("index exploded"))
    monkeypatch.setattr(fast, "match", boom)
    assert fastpaths.match("jasper", "show my latest emails") is not None   # an index failure never breaks chat


async def test_jasper_tool_wraps_results_as_untrusted_and_taints(idx):
    tok = untrusted.begin()
    try:
        out = await jasper_tools.run_tool("knowledge_search", {"query": "offer letter"}, "jasper")
        assert out.startswith('<untrusted source="knowledge"') and "Offer letter" in out
        assert untrusted.is_tainted()
    finally:
        untrusted.end(tok)


def test_tool_is_listed_for_jasper_only_and_has_a_description():
    assert "knowledge_search" in jasper_tools.tools_for("jasper")
    assert "knowledge_search" not in jasper_tools.tools_for("messenger")
    assert "knowledge_search" in jasper_tools.HELP


async def test_tool_off_message_is_not_wrapped_and_errors_pass_through(idx):
    service.configure(enabled=False)
    out = await jasper_tools.run_tool("knowledge_search", {"query": "x"}, "jasper")
    assert out.startswith("error: the local index is switched off")


def test_chatmode_offers_the_tool_for_search_questions():
    from agents import chatmode
    allowed = jasper_tools.tools_for("jasper")
    sub = chatmode.tool_subset("what did Kunal say about the invoice", allowed)
    assert sub is not None and "knowledge_search" in sub


def test_routes_registered():
    from main import app
    paths = {(r.path, tuple(sorted(r.methods or []))) for r in app.routes if hasattr(r, "methods")}
    flat = {p for p, _ in paths}
    for p in ("/api/index/status", "/api/index/search", "/api/index/settings", "/api/index/sync", "/api/index/exclusions", "/api/index",
              "/remote/v1/index", "/remote/v1/index/sync"):
        assert p in flat, p
    assert any(job in open(__import__("main").__file__, encoding="utf-8").read() for job in ("__knowledge_sync__",))


async def test_api_handlers(idx):
    from api.routes import knowledge_index as api
    st = await api.status()
    assert st["enabled"] and st["total_documents"] == 2 and "content" not in json.dumps(st).lower().replace("encryption", "")
    r = await api.search(api.SearchIn(query="offer letter"))
    assert r["results"][0]["doc_id"] == "gmail:1" and r["fresh"]
    s = await api.settings(api.SettingsIn(retention_days=30))
    assert s["retention_days"] == "30"
    assert (await api.add_exclusion(api.ExclusionIn(kind="sender", value="kunal@a.com")))["ok"]
    assert (await api.search(api.SearchIn(query="offer letter")))["results"] == []          # excluded sender removed from the index
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        await api.add_exclusion(api.ExclusionIn(kind="bogus", value="x"))
    assert e.value.status_code == 400
    assert (await api.wipe())["wiped"] and (await api.status())["total_documents"] == 0
    service.configure(enabled=False)
    with pytest.raises(HTTPException) as e2:
        await api.search(api.SearchIn(query="x"))
    assert e2.value.status_code == 409


async def test_settings_are_clamped(idx):
    assert service.configure(retention_days=1)["retention_days"] == "7"
    assert service.configure(backfill_days=99999)["backfill_days"] == "3650"
