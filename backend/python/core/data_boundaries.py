"""Data-boundary report: where does data leave this PC? Derived from the live configuration, never hand-written.

Idea from OpenJarvis `jarvis scan --data-boundaries` (security/data_boundary_audit.py, Apache-2.0); implementation is ours.
The report holds names, hosts and counts only: never keys, message text or file contents.
Other features add their flow by appending a function to FLOWS (B1 knowledge index, B3 traces, C3 digest, C4 speech back-ends ...).
See docs/openjarvis-adoption/A3-data-boundary-report.md.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

log = logging.getLogger("jasper.boundaries")
SCHEMA = 1
ROOT = Path(__file__).resolve().parents[3]
STORAGE = ROOT / "storage"
RISK_ORDER = {"warn": 0, "notice": 1, "info": 2}
STATUS_ORDER = {"active": 0, "configured": 1, "off": 2}


def host_of(url: str) -> str:
    """Hostname only: no scheme, credentials, path or query."""
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def flow(id: str, name: str, destination: str, data: str, status: str, risk: str, when: str, how_to_disable: str, detail: str = "") -> dict:
    return {"id": id, "name": name, "destination": destination, "data": data, "status": status, "risk": risk, "when": when,
            "how_to_disable": how_to_disable, "detail": detail}


# ---- flows: each takes the snapshot dict and returns a list of flow dicts ----

def _chat_models(s: dict) -> list[dict]:
    out = []
    for p in s.get("providers", []):
        if p.get("local"):
            continue
        host = host_of(p.get("base_url", "")) or p.get("kind", "")
        if p.get("kind") == "cli":
            host = f"{p.get('slug')} (command-line tool, which contacts its own service)"
        status = "active" if p.get("has_key") and p.get("enabled", True) else "off"
        out.append(flow(f"chat:{p['slug']}", f"Chat model: {p.get('name') or p['slug']}", host,
                        "your messages, the system prompt, tool results and recalled memory snippets sent to the model", status,
                        "warn" if status == "active" else "info", "every chat turn that routes to this provider",
                        "Settings > AI Providers: disable the provider, or remove its key from the vault"))
    if not out:
        out.append(flow("chat:none", "Chat models", "none", "nothing", "off", "info", "-", "no cloud provider has a key"))
    return out


def _speech_to_text(s: dict) -> list[dict]:
    host = host_of(s.get("stt_base_url", ""))
    return [flow("stt", "Speech-to-text", host or "not configured", "the audio of each voice message you send",
                 "active" if s.get("stt_has_key") else "off", "warn" if s.get("stt_has_key") else "info", "when you speak to Jasper",
                 "Do not use the microphone, or remove the AI key")]


def _text_to_speech(s: dict) -> list[dict]:
    out = [flow("tts", "Text-to-speech", "Microsoft Edge online voices (speech.platform.bing.com)", "the text of each reply that is spoken aloud",
                "active", "warn", "when a reply is read aloud (voice mode, digest audio)",
                "Turn off spoken replies in the app")]
    fb = s.get("tts_fallback_host")
    if fb:
        out.append(flow("tts_fallback", "Text-to-speech (fallback voice)", fb, "the text of a reply, only when the first voice fails",
                        "active", "warn", "only if Edge voices are down or too slow", "Remove TTS_FALLBACK_BASE_URL / TTS_FALLBACK_API_KEY from the settings"))
    return out


def _embeddings(s: dict) -> list[dict]:
    e = s.get("embedding", {})
    if not e.get("configured"):
        return [flow("embeddings", "Memory embeddings", "none", "nothing", "off", "info", "-", "no embeddings provider key is set", "memory recall stays off")]
    live = e.get("space_ok")
    return [flow("embeddings", "Memory embeddings", host_of(e.get("base_url", "")), "sanitised text of memories and of each recall query",
                 "active" if live else "configured", "warn" if live else "notice", "when memory is saved or searched",
                 "Remove EMBEDDING_API_KEY from the vault", "recall is on" if live else "key set but memories are not re-embedded yet, so nothing is sent")]


def _google(s: dict) -> list[dict]:
    n = int(s.get("google_accounts", 0))
    return [flow("google", "Google (Gmail, Drive, Calendar)", "googleapis.com", "API calls in both directions; mail and file content is read into the PC",
                 "active" if n else "off", "notice" if n else "info", "when Jasper reads or sends mail, files or events",
                 "Disconnect Google in Settings", f"{n} account(s) connected")]


def _connectors(s: dict) -> list[dict]:
    names = s.get("connectors", [])
    if not names:
        return []
    return [flow("mcp", "Connectors (MCP)", ", ".join(names[:8]) + (" ..." if len(names) > 8 else ""), "whatever each tool call is given, as chosen by the bot using it",
                 "active", "notice", "when a bot uses a connector (writes need approval)", "Settings > Connectors: disable the connector",
                 f"{len(names)} enabled")]


def _phone_link(s: dict) -> list[dict]:
    return [flow("phone", "Phone link", "your phone, through Tailscale (end-to-end encrypted)", "chat, approvals, notifications between PC and phone",
                 "active" if s.get("paired_devices") else "configured", "info", "when the phone app is used",
                 "Revoke the device in Settings > Devices", "nothing is exposed on the public internet")]


def _knowledge_index(s: dict) -> list[dict]:
    k = s.get("knowledge")
    if not k:
        return []
    on = bool(k.get("enabled"))
    return [flow("knowledge", "Local mail/Drive/Calendar index", "this PC only (storage/knowledge)", "a searchable copy of your mail, Drive and calendar text; key-like strings are redacted",
                 "active" if on else "off", "info", "kept in sync every 10 minutes while switched on",
                 "Settings > Mail & Drive index: switch off, or Delete my copy",
                 f"{k.get('documents', 0)} items, {k.get('size_mb', 0)} MB; not encrypted by Jazper (use BitLocker)" if on else "switched off: nothing is copied")]


def _hands_screen(s: dict) -> list[dict]:
    h = s.get("hands")
    if not h:
        return []
    on = bool(h.get("enabled") and h.get("provider") and h.get("consented"))
    return [flow("hands_screen", "Control my PC: screen pictures", h.get("provider") or "no model chosen",
                 "a 1280-pixel picture of your whole screen several times a second, but ONLY while a computer-control task you started is running; "
                 "pictures are never saved; password managers, banking and approval windows are never captured",
                 "active" if on else "off", "warn" if on else "info", "only during a task you approved (Esc twice or Stop ends it)",
                 "Settings > Control my PC: switch it off, or withdraw the provider's permission", "off by default; the typed lines and results stay on this PC")]


def _push(s: dict) -> list[dict]:
    n = int(s.get("push_tokens", 0))
    return [flow("push", "Phone push notifications", "exp.host (Expo push service)", "a short title (60 characters) and a short body (100 characters) of each notification",
                 "active" if n else "off", "notice" if n else "info", "when Jasper notifies the phone (approvals, alerts, digest)",
                 "Revoke the device or turn notifications off in the phone app", f"{n} device(s) registered; details are fetched by the app after opening")]


def _web_search(s: dict) -> list[dict]:
    return [flow("websearch", "Web search", "duckduckgo.com, wikipedia.org, Google Custom Search (if a key is set)", "the search words a bot chooses",
                 "configured", "notice", "when a bot searches the web", "remove the web-search tools from the bot, or the Google search key")]


def _local_stores(s: dict) -> list[dict]:
    out = []
    for name, size in sorted(s.get("stores", {}).items()):
        out.append(flow(f"local:{name}", f"Local store: {name}", "this PC only", "stays on this PC", "active", "info", "-",
                        f"delete storage/{name} (it is rebuilt or recreated if needed)", f"{size / 1e6:.1f} MB"))
    return out


def _no_telemetry(s: dict) -> list[dict]:
    return [flow("telemetry", "Telemetry and analytics", "none", "nothing is sent", "off", "info", "-", "nothing to disable",
                 "Jazper has no analytics or crash reporting that leaves the PC")]


FLOWS: list[Callable[[dict], list[dict]]] = [_chat_models, _speech_to_text, _text_to_speech, _embeddings, _google, _connectors, _knowledge_index, _hands_screen, _push, _web_search, _phone_link, _local_stores, _no_telemetry]


def build(snapshot: dict) -> dict:
    """Pure: snapshot in, report out. A flow function that raises is reported as a finding, never hides the others."""
    rows: list[dict] = []
    for fn in FLOWS:
        try:
            rows += fn(snapshot)
        except Exception as e:  # noqa: BLE001
            log.warning("boundary flow %s failed: %s", fn.__name__, e)
            rows.append(flow(fn.__name__, fn.__name__.strip("_"), "unknown", "could not be determined", "off", "notice", "-", "check the log", "error while collecting"))
    rows.sort(key=lambda r: (RISK_ORDER.get(r["risk"], 9), STATUS_ORDER.get(r["status"], 9), r["id"]))
    third = [r for r in rows if r["status"] == "active" and r["risk"] in ("warn", "notice") and not r["id"].startswith("local:")]
    return {"schema": SCHEMA, "summary": {"flows": len(rows), "sending_now": len(third), "warnings": sum(1 for r in rows if r["risk"] == "warn" and r["status"] == "active")}, "flows": rows}


def _dir_size(p: Path) -> int:
    total = 0
    try:
        for f in p.rglob("*"):
            try:
                if f.is_file():
                    total += f.stat().st_size
            except OSError:
                continue
    except OSError:
        pass
    return total


async def collect() -> dict:
    """Gather the snapshot from the real configuration. Each source is optional: a failing one is skipped, not fatal."""
    snap: dict = {"providers": [], "connectors": [], "stores": {}}
    from core.config import settings
    try:
        from memory.db import aio
        from core.llm.registry import _secret
        for r in await aio.fetch("SELECT slug, name, kind, base_url, secret_name, secret_env, local, enabled FROM shared.llm_providers"):
            snap["providers"].append({"slug": r["slug"], "name": r["name"], "kind": r["kind"], "base_url": r["base_url"] or "", "local": bool(r["local"]),
                                      "enabled": bool(r["enabled"]), "has_key": bool(r["kind"] == "cli" or _secret(r))})
        snap["connectors"] = [r["name"] for r in await aio.fetch("SELECT name FROM shared.mcp_connectors WHERE enabled")]
    except Exception as e:  # noqa: BLE001 - database down: the rest of the report is still useful
        log.info("boundary snapshot: providers unavailable (%s)", e)
    snap["stt_base_url"] = settings.AI_BASE_URL
    snap["stt_has_key"] = bool(settings.AI_API_KEY)
    try:
        from core import speech_backends
        if speech_backends.BACKENDS["openai_compat"].configured() and "openai_compat" in speech_backends.chain():
            snap["tts_fallback_host"] = host_of(speech_backends.BACKENDS["openai_compat"]._get("TTS_FALLBACK_BASE_URL"))
    except Exception:  # noqa: BLE001
        pass
    try:
        from core.services import embedding_service as es
        snap["embedding"] = {"configured": es.configured(), "space_ok": es.memory_space_ok(), "base_url": settings.EMBEDDING_BASE_URL}
    except Exception:  # noqa: BLE001
        snap["embedding"] = {}
    try:
        from memory.db import aio
        snap["google_accounts"] = (await aio.fetch("SELECT count(*) AS n FROM gmail_tokens"))[0]["n"]
    except Exception:  # noqa: BLE001
        snap["google_accounts"] = 0
    try:
        from knowledge import service as ksvc
        ks = ksvc.status()
        snap["knowledge"] = {"enabled": ks["enabled"], "documents": ks["total_documents"], "size_mb": ks["size_mb"]}
    except Exception:  # noqa: BLE001
        snap["knowledge"] = None
    try:
        from hands import service as hsvc
        hs = hsvc.settings()
        snap["hands"] = {"enabled": hs["enabled"], "provider": hsvc.provider_of(hs["vision_model"]), "consented": hsvc.provider_of(hs["vision_model"]) in hs["consented"]}
    except Exception:  # noqa: BLE001
        snap["hands"] = None
    try:
        from memory.db import aio
        snap["push_tokens"] = (await aio.fetch("SELECT count(*) AS n FROM shared.devices WHERE NOT revoked AND push_token LIKE 'ExponentPushToken%'"))[0]["n"]
    except Exception:  # noqa: BLE001
        snap["push_tokens"] = 0
    try:
        from memory.db import aio
        snap["paired_devices"] = (await aio.fetch("SELECT count(*) AS n FROM shared.devices WHERE NOT revoked"))[0]["n"]
    except Exception:  # noqa: BLE001
        snap["paired_devices"] = 0
    for name in ("logs", "state", "knowledge", "hands", "user", "attachments", "backups"):
        d = STORAGE / name
        if d.exists():
            snap["stores"][name] = _dir_size(d)
    return snap


async def report() -> dict:
    return build(await collect())
