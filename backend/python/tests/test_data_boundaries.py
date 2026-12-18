"""A3: the data-boundary report reflects the configuration, leaks nothing, and a guard forces new outbound modules to be registered."""
import json
import re
import subprocess
from pathlib import Path

import pytest

from core import data_boundaries as db

BACKEND = Path(__file__).resolve().parents[1]

SNAP = {
    "providers": [
        {"slug": "groq", "name": "Groq", "kind": "openai_compat", "base_url": "https://user:SECRETPASS@api.groq.com/openai/v1?key=abc", "local": False, "enabled": True, "has_key": True},
        {"slug": "openrouter", "name": "OpenRouter", "kind": "openai_compat", "base_url": "https://openrouter.ai/api/v1", "local": False, "enabled": True, "has_key": False},
        {"slug": "lm", "name": "Local", "kind": "openai_compat", "base_url": "http://127.0.0.1:1234", "local": True, "enabled": True, "has_key": True},
    ],
    "connectors": ["github", "slack"], "stt_base_url": "https://api.groq.com/openai/v1", "stt_has_key": True,
    "embedding": {"configured": True, "space_ok": False, "base_url": "https://api.jina.ai/v1"},
    "google_accounts": 1, "paired_devices": 1, "push_tokens": 1, "stores": {"logs": 5_000_000, "state": 1000},
}


def _by_id(rep):
    return {f["id"]: f for f in rep["flows"]}


def test_report_reflects_configuration():
    rep = db.build(SNAP)
    f = _by_id(rep)
    assert rep["schema"] == db.SCHEMA
    assert f["chat:groq"]["status"] == "active" and f["chat:groq"]["destination"] == "api.groq.com"
    assert f["chat:openrouter"]["status"] == "off"  # no key -> nothing is sent
    assert "chat:lm" not in f  # local provider does not leave the PC
    assert f["embeddings"]["status"] == "configured" and f["embeddings"]["risk"] == "notice"  # key set, memories not re-embedded: nothing sent yet
    assert f["google"]["status"] == "active" and f["push"]["status"] == "active" and f["mcp"]["destination"] == "github, slack"
    assert f["telemetry"]["destination"] == "none"
    assert rep["summary"]["warnings"] >= 2


def test_embeddings_live_is_a_warning_and_missing_key_is_off():
    live = _by_id(db.build({**SNAP, "embedding": {"configured": True, "space_ok": True, "base_url": "https://api.jina.ai/v1"}}))["embeddings"]
    assert live["status"] == "active" and live["risk"] == "warn"
    off = _by_id(db.build({**SNAP, "embedding": {"configured": False}}))["embeddings"]
    assert off["status"] == "off"


def test_no_credentials_paths_or_content_in_output():
    text = json.dumps(db.build(SNAP))
    assert "SECRETPASS" not in text and "key=abc" not in text and "/openai/v1" not in text
    assert not re.search(r"(sk-|gsk_|AIza|Bearer )", text)
    assert str(db.ROOT) not in text


def test_stable_ordering_and_warnings_first():
    a, b = db.build(SNAP), db.build(SNAP)
    assert [f["id"] for f in a["flows"]] == [f["id"] for f in b["flows"]]
    risks = [db.RISK_ORDER[f["risk"]] for f in a["flows"]]
    assert risks == sorted(risks)


def test_a_failing_flow_does_not_hide_the_others(monkeypatch):
    def boom(s):
        raise RuntimeError("x")
    monkeypatch.setattr(db, "FLOWS", [boom, db._text_to_speech])
    rep = db.build(SNAP)
    assert {f["id"] for f in rep["flows"]} == {"boom", "tts"}


def test_every_flow_has_a_disable_hint():
    for f in db.build(SNAP)["flows"]:
        assert f["how_to_disable"] and f["destination"] and f["data"]


async def test_collect_survives_a_dead_database(monkeypatch):
    from memory.db import aio

    async def dead(*a, **k):
        raise ConnectionError("db down")

    monkeypatch.setattr(aio, "fetch", dead)
    rep = await db.report()
    ids = {f["id"] for f in rep["flows"]}
    assert "tts" in ids and "telemetry" in ids and "google" in ids


def test_both_endpoints_are_registered():
    from main import app
    paths = {r.path for r in app.routes}
    assert "/api/system/data-boundaries" in paths and "/remote/v1/data-boundaries" in paths


# Every module that talks to the internet must be listed here with the flow that covers it. A new module fails this test until you decide
# what it sends and add (or point to) a flow in core/data_boundaries.py.
OUTBOUND = {
    "agents/roster/phantom_agent.py": "web page fetch (SSRF-guarded), user/bot chosen URL",
    "agents/roster/pulse_agent.py": "local API call",
    "agents/roster/scribe_agent.py": "local API call",
    "api/routes/agent_tools.py": "websearch + local calls",
    "api/routes/agents.py": "local API call",
    "api/routes/dashboard.py": "local API call",
    "api/routes/models.py": "chat:* provider model lists",
    "api/routes/phases.py": "local API call",
    "api/routes/voice.py": "stt",
    "api/routes/voice2.py": "tts",
    "api/routes/voice_profile.py": "tts voice list",
    "core/speech_backends.py": "tts back-ends (Edge voices; optional fallback voice provider, off unless configured)",
    "core/files/service.py": "URL file viewer (SSRF-guarded, off by default)",
    "core/llm/providers.py": "chat:*",
    "core/providers/ai_provider.py": "chat:* / stt",
    "core/push.py": "push",
    "core/services/calendar_service.py": "google",
    "core/services/embedding_service.py": "embeddings",
    "core/services/gmail_service.py": "google",
    "core/services/knowledge_service.py": "URL ingest (SSRF-guarded)",
    "core/services/search_service.py": "websearch",
    "core/services/service_registry.py": "connector health checks",
    "core/services/telegram_bot.py": "telegram (off by founder decision)",
    "core/services/telegram_service.py": "telegram (off by founder decision)",
    "core/ssrf.py": "the guarded fetch itself",
    "hands/providers/base.py": "hands_screen (only reads httpx error types to explain a failed model call; it makes no request. Screen pictures go out through core/llm, flow chat:*)",
    "hands/redact.py": "none (text scrubber: mentions urllib.request URLs it removes; makes no request)",
    "evalset/runner.py": "local API call to the test backend",
    "evalset/judge.py": "chat:* (test prompts and answers only, to the configured cloud model)",
}
PATTERN = (r"^\s*(import|from) (httpx|requests|aiohttp|edge_tts|smtplib|urllib\.request|websockets|openai|groq|boto3|google\.)"
           r"|\b(httpx|requests|aiohttp)\.(get|post|put|AsyncClient|Client|request|Session)|edge_tts\.|smtplib\.|urllib\.request|AsyncOpenAI|openai\.OpenAI")


def test_new_outbound_modules_must_be_registered():
    found = set()
    rx = re.compile(PATTERN, re.M)
    for p in BACKEND.rglob("*.py"):
        rel = p.relative_to(BACKEND).as_posix()
        if rel.startswith(("tests/", ".venv/", "venv/")) or "site-packages" in rel:
            continue
        try:
            if rx.search(p.read_text(encoding="utf-8", errors="ignore")):
                found.add(rel)
        except OSError:
            continue
    new = sorted(found - set(OUTBOUND))
    gone = sorted(set(OUTBOUND) - found)
    assert not new, f"new module(s) talk to the internet; register them in OUTBOUND and core/data_boundaries.py: {new}"
    assert not gone, f"OUTBOUND lists modules that no longer make outbound calls; remove them: {gone}"
