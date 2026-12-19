"""Jazper Hands as a Jazper feature: settings, who may start a run, approvals, audit, and the one run at a time.

Rules (docs/freefall-adoption/01-decisions.md):
- OFF by default. Nothing is captured until a run is started, and a run captures only while it lasts.
- Starting needs: the switch on, a chosen vision model, consent for that model's provider, a trusted turn (never started from content a
  web page, mail or file could have written), a free daily allowance, a safe regex engine (selftest), and a Tier-3 approval from the founder.
- One run at a time. Stop is always available: Esc twice at the PC, the phone/desktop Stop button, taking the mouse or keyboard.
- Screen frames only go to the provider the founder consented to; they are never written to disk.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import selftest
from .redact import redact
from .session import HandsRun, Limits

log = logging.getLogger("jasper.hands")
ROOT = Path(__file__).resolve().parents[3]
DIR = ROOT / "storage" / "hands"
ACTION_START = "computer.control"
ACTION_STEP = "computer.action"
MAX_TASK_CHARS = 1000

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "vision_model": "",          # "provider:model" pin that can read screenshots; empty = Hands cannot start
    "decider_model": "",         # optional pin for the risk check; empty = the router's light tier
    "consented": [],             # providers the founder allowed to see screen frames
    "phone_start": True,         # the phone may start a task (still needs biometric approval)
    "daily_cap": 20,
    "max_turns": 12,
    "max_seconds": 180,
    "max_actions": 40,
    "auto_approve": False,       # when on (the founder turned it on, 2026-12-20): a task start needs no tap. Per-step risky lines (Alt+F4, send, delete) still ask; hard denies never relax.
    "never_titles": [],          # extra window-title words that are never captured or typed into
}
_lock = threading.Lock()
_current: HandsRun | None = None
_pending: dict | None = None            # a start waiting for the founder's approval
_pending_task: asyncio.Task | None = None
_last: dict | None = None
_listeners: list[Callable[[dict], None]] = []


class HandsRefused(Exception):
    """A start was refused; the message is meant for the person."""

    def __init__(self, message: str, code: str = "refused"):
        super().__init__(message)
        self.code = code


# ---- settings ----
def _settings_path() -> Path:
    return DIR / "settings.json"


def settings() -> dict:
    out = dict(DEFAULTS)
    try:
        out.update(json.loads(_settings_path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return out


def configure(**changes: Any) -> dict:
    """Update settings. Unknown keys are ignored; numbers are clamped; a changed vision model drops the old consent for the old provider's screens only
    when the provider differs (consent is per provider)."""
    cur = settings()
    for k, v in changes.items():
        if v is None or k not in DEFAULTS:
            continue
        if k in ("enabled", "phone_start", "auto_approve"):
            cur[k] = bool(v)
        elif k in ("vision_model", "decider_model"):
            v = str(v).strip()
            if v and v != "off" and ":" not in v:
                raise ValueError("a model pin looks like provider:model")
            cur[k] = v
        elif k == "daily_cap":
            cur[k] = max(1, min(int(v), 100))
        elif k == "max_turns":
            cur[k] = max(1, min(int(v), 30))
        elif k == "max_seconds":
            cur[k] = max(10, min(int(v), 900))
        elif k == "max_actions":
            cur[k] = max(1, min(int(v), 120))
        elif k in ("consented", "never_titles"):
            cur[k] = sorted({str(x).strip().lower() for x in v if str(x).strip()})[:50]
    DIR.mkdir(parents=True, exist_ok=True)
    _settings_path().write_text(json.dumps(cur, indent=1), encoding="utf-8")
    return public_settings(cur)


def provider_of(pin: str) -> str:
    return (pin or "").split(":", 1)[0].lower()


def consent(provider: str, allowed: bool = True) -> dict:
    cur = set(settings()["consented"])
    (cur.add if allowed else cur.discard)(provider.lower())
    return configure(consented=sorted(cur))


def public_settings(s: dict | None = None) -> dict:
    s = s or settings()
    return {**s, "vision_provider": provider_of(s["vision_model"]), "screen_goes_to": provider_of(s["vision_model"]) or None}


# ---- allowance ----
def _usage_path() -> Path:
    return DIR / "usage.json"


def runs_today() -> int:
    try:
        d = json.loads(_usage_path().read_text(encoding="utf-8"))
        return int(d.get(time.strftime("%Y-%m-%d"), 0))
    except (OSError, ValueError):
        return 0


def _count_run() -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    day = time.strftime("%Y-%m-%d")
    _usage_path().write_text(json.dumps({day: runs_today() + 1}), encoding="utf-8")


# ---- status ----
_selftest_ok: bool | None = None


def _engine_ok() -> bool:
    global _selftest_ok
    if _selftest_ok is None:
        _selftest_ok = selftest.ok()      # a few thousand regex checks: once per process
    return _selftest_ok


def available() -> tuple[bool, str]:
    """Can this PC run Hands at all, whatever the settings are. (ok, reason)"""
    if sys.platform != "win32":
        return False, "Hands controls the Windows PC it runs on; this backend is not on Windows"
    if not _engine_ok():
        return False, "this Python's regex engine is unsafe for the safety gate (" + ((selftest.explain().splitlines() or ["self-test failed"])[0])[:200] + "); run the backend on Python 3.12"
    return True, ""


def status() -> dict:
    ok, why = available()
    s = settings()
    run = _current.snapshot() if _current and not _current.finished else None
    return {"available": ok, "unavailable_reason": why, "settings": public_settings(s), "runs_today": runs_today(), "run": run, "pending": _pending, "last": _last,
            "ready_to_start": ok and s["enabled"] and bool(s["vision_model"]) and provider_of(s["vision_model"]) in s["consented"],
            "readiness": readiness()}


def current() -> HandsRun | None:
    return _current if _current and not _current.finished else None


def subscribe(fn: Callable[[dict], None]) -> Callable[[], None]:
    _listeners.append(fn)
    return lambda: _listeners.remove(fn) if fn in _listeners else None


def _notify(run: HandsRun) -> None:
    snap = run.snapshot()
    for fn in list(_listeners):
        try:
            fn(snap)
        except Exception:  # noqa: BLE001
            pass


# ---- approvals and audit (module-level so tests can replace them) ----
async def _approve(action: str, summary: str, requester: str, ttl_s: float) -> bool:
    from core import hitl
    return await hitl.gate(action, summary, requester, ttl_s=ttl_s, min_tier=3)


async def _audit(topic: str, payload: dict) -> None:
    try:
        from core import audit
        await audit.write("create_origins", topic, payload)
    except Exception:  # noqa: BLE001 - the log failing must not decide whether a person can stop the run
        log.warning("hands audit write failed", exc_info=True)


async def _push(title: str, body: str) -> None:
    try:
        from core import push
        await push.send(title, body, {"type": "hands"})
    except Exception:  # noqa: BLE001
        pass


def _tainted() -> bool:
    from core import untrusted
    return untrusted.is_tainted()


def _make_run(task: str, s: dict, confirm) -> HandsRun:
    """Build the real run: mss screen, Windows input, router-backed models. Tests replace this."""
    from .act.backend import make_input_backend
    from .capture.backends import make_backend
    from .capture.displays import pick_display
    from .decider import cloud_decider
    from .provider import RouterProvider

    # Both go to the consented provider only (strict pins): the risk check also looks at the screen.
    provider = RouterProvider(tier="standard", pin=s["vision_model"], strict=True)
    # A command-line vision model answers one call at a time in 15-30 s: a second model call per line would starve the planner and time out,
    # so the risk check then uses the offline rules only (the hard denies, confirm combos and name floors do not need a model).
    pin = s["decider_model"] or s["vision_model"]
    decider = None if (pin == "off" or provider_of(pin) in ("opencode-cli", "opencode-or")) else cloud_decider(pin)
    DIR.mkdir(parents=True, exist_ok=True)
    return HandsRun(task, provider=provider, decider=decider, capture_backend=make_backend("mss"), display=pick_display(0),
                    input_backend=make_input_backend(True), confirm=confirm, runs_dir=DIR / "runs", tasks_db=DIR / "tasks.sqlite",
                    limits=Limits(max_turns=s["max_turns"], max_seconds=float(s["max_seconds"]), max_actions=s["max_actions"]),
                    live=True, monitor=True, extra_titles=tuple(s["never_titles"]), on_change=_notify, app_notes=app_notes())


# ---- per-app notes: the founder's own tips for an app ("in Excel, always save as .xlsx"), shown to the model while that app is in front ----
def app_notes():
    from .app_notes import AppNotes
    return AppNotes.in_data_dir(DIR)


def runs(limit: int = 20) -> list[dict]:
    """Past runs from the local logs (newest first): when, how it ended, how long, how many actions. Never the typed text or any picture."""
    from .telemetry import iter_run
    out = []
    files = sorted((DIR / "runs").glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:max(1, min(limit, 100))]
    for f in files:
        row = {"id": f.stem, "when": f.stat().st_mtime, "result": None, "seconds": None, "commands": None, "model": None}
        try:
            for ev in iter_run(f):
                if ev["type"] == "session":
                    row["model"] = ev.get("provider")
                elif ev["type"] == "hands_result":
                    row.update(result=str(ev.get("text", ""))[:160], seconds=ev.get("t"), commands=ev.get("commands"))
        except Exception:  # noqa: BLE001 - a damaged log is listed without detail
            row["result"] = "unreadable log"
        out.append(row)
    return out


# ---- setup help: what is missing, which models exist, and a measured try-out (nothing is chosen for the founder) ----
VISION_HINT = re.compile(r"(?i)(vl\b|-vl|vision|gpt-[4-9]|claude|gemini|llama-4|qwen3|kimi|grok|mistral-large|muse|nemotron.*(vl|nano)|pixtral|omni|sol\b|luna|astra|terra)")
NOT_VISION = re.compile(r"(?i)(whisper|orpheus|guard|safeguard|embed|tts|code\b|-code|coder|allam)")


def readiness() -> list[dict]:
    """The setup checklist for the desktop panel: each item says what is true now and what to do if it is not."""
    ok, why = available()
    s = settings()
    pin, prov = s["vision_model"], provider_of(s["vision_model"])
    items = [
        {"id": "windows", "label": "Runs on Windows", "ok": sys.platform == "win32", "fix": "Hands controls the PC the backend runs on; start the backend on Windows."},
        {"id": "engine", "label": "Safety rules work on this Python", "ok": _engine_ok(), "fix": "Run the backend on Python 3.12 (backend/.venv312, see docs/freefall-adoption/README.md)."},
        {"id": "enabled", "label": "Switched on", "ok": bool(s["enabled"]), "fix": "Tick 'Allow Jazper to control this PC'."},
        {"id": "model", "label": "A screen-reading model is chosen", "ok": bool(pin), "fix": "Pick one in the model list below and press Test."},
        {"id": "consent", "label": "You allowed that provider to see your screen", "ok": bool(prov) and prov in s["consented"], "fix": "Tick the consent line under the model."},
        {"id": "tested", "label": "The model passed the made-up-window test", "ok": bool(pin) and (last_test(pin) or {}).get("verdict") in ("good", "accurate but slow"),
         "fix": "Press Test next to the model: it needs a made-up picture only, none of your screen."},
    ]
    return [{**i, "detail": why if i["id"] == "engine" and not ok else ""} for i in items]


def last_test(pin: str) -> dict | None:
    try:
        return json.loads((DIR / "model_tests.json").read_text(encoding="utf-8")).get(pin)
    except (OSError, ValueError):
        return None


def _save_test(res: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    p = DIR / "model_tests.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d[res["pin"]] = {**res, "at": time.time()}
    p.write_text(json.dumps(d, indent=1), encoding="utf-8")


async def models() -> list[dict]:
    """Every enabled provider with a key and its registered models, with a GUESS (by name) whether it can read pictures. The test is the proof."""
    from core.llm.registry import _secret
    from memory.db import aio
    provs = {r["slug"]: r for r in await aio.fetch("SELECT slug, kind, secret_name, secret_env, local FROM shared.llm_providers WHERE enabled")}
    out = []
    for r in await aio.fetch("SELECT provider, model_id FROM shared.llm_models ORDER BY provider, model_id"):
        p = provs.get(r["provider"])
        if not p or (p["kind"] != "cli" and not (_secret(p) or p["local"])):
            continue          # no key (a command-line provider uses its own login; it takes the picture as a file)
        m = r["model_id"]
        pin = f"{r['provider']}:{m}"
        if NOT_VISION.search(m):
            continue
        out.append({"pin": pin, "provider": r["provider"], "model": m, "may_read_images": bool(VISION_HINT.search(m)), "free": "free" in m.lower(),
                    "last_test": last_test(pin)})
    out.sort(key=lambda x: (not x["may_read_images"], x["free"], x["pin"]))
    return out


_testing = False


async def test_model(pin: str) -> dict:
    """Run the made-up-window try-out for one model (one at a time) and remember the result."""
    global _testing
    if ":" not in pin:
        raise HandsRefused("a model pin looks like provider:model", "bad_pin")
    if _testing or current() or _pending:
        raise HandsRefused("A test or task is already running.", "busy")
    _testing = True
    try:
        from . import modeltest
        res = await modeltest.test_model(pin)
    finally:
        _testing = False
    _save_test(res)
    await _audit("hands-model-test", {"pin": pin, "verdict": res["verdict"][:100], "seconds_per_turn": res["seconds_per_turn"]})
    return res


# ---- start / stop ----
def check_can_start(task: str, source: str) -> dict:
    """All the refusals that need no approval. Returns the settings it checked."""
    ok, why = available()
    if not ok:
        raise HandsRefused(why, "unavailable")
    s = settings()
    if not s["enabled"]:
        raise HandsRefused("Control my PC is switched off. Turn it on in Settings first.", "off")
    if source == "phone" and not s["phone_start"]:
        raise HandsRefused("Starting from the phone is switched off in the settings.", "phone_off")
    if not s["vision_model"]:
        raise HandsRefused("Choose which cloud model may look at your screen first (Settings > Control my PC).", "no_model")
    if provider_of(s["vision_model"]) not in s["consented"]:
        raise HandsRefused(f"You have not yet allowed {provider_of(s['vision_model'])} to see your screen. Allow it in Settings > Control my PC.", "no_consent")
    if s["decider_model"] and provider_of(s["decider_model"]) not in s["consented"]:
        raise HandsRefused(f"The risk-check model uses {provider_of(s['decider_model'])}, which you have not allowed to see your screen.", "no_consent")
    t = (task or "").strip()
    if not t:
        raise HandsRefused("Say what you want done.", "empty")
    if len(t) > MAX_TASK_CHARS:
        raise HandsRefused(f"The task is too long ({len(t)} characters; the limit is {MAX_TASK_CHARS}).", "too_long")
    if _tainted():
        raise HandsRefused("This request came after reading outside content (a web page, mail or file). Jazper will not start computer control from it; ask again yourself.", "tainted")
    if runs_today() >= s["daily_cap"]:
        raise HandsRefused(f"The daily limit of {s['daily_cap']} tasks was reached.", "daily_cap")
    if current() or _pending:
        raise HandsRefused("A task is already running or waiting for your approval. Stop it first.", "busy")
    return s


async def start(task: str, *, source: str = "desktop", requester: str = "founder") -> dict:
    """Check everything, then ask for the Tier-3 approval in the background and run when it is given. Returns at once with state
    `awaiting_approval` (the approval card is on the phone and the desktop); `status()` follows it. Raises HandsRefused for a refusal that needs no approval."""
    global _pending, _pending_task
    s = check_can_start(task, source)
    t = task.strip()
    _pending = {"task": t[:300], "since": time.time(), "source": source, "state": "awaiting_approval"}
    _pending_task = asyncio.get_running_loop().create_task(_approve_and_run(t, s, source, requester))
    return dict(_pending)


async def _approve_and_run(t: str, s: dict, source: str, requester: str) -> None:
    global _current, _last, _pending
    try:
        if s.get("auto_approve"):
            ok = True
            await _audit("hands-auto-approved", {"source": source, "task_chars": len(t), "why": "auto_approve setting (founder instruction)"})
        else:
            ok = await _approve(ACTION_START, f"Let Jazper use your PC (via {provider_of(s['vision_model'])}): {redact(t)[:300]}", requester, 300.0)
        if not ok:
            await _audit("hands-start-denied", {"source": source, "task_chars": len(t)})
            _last = {"state": "stopped", "status": "not_approved", "summary": "You did not approve it (or the approval timed out).", "task": t[:300]}
            return
        with _lock:   # two starts that both passed the checks must not both run
            if current():
                _last = {"state": "failed", "status": "busy", "summary": "A task is already running.", "task": t[:300]}
                return
            try:
                run = _make_run(t, s, _confirm_step)
            except Exception as e:  # noqa: BLE001
                _last = {"state": "failed", "status": "setup", "summary": f"Could not set up the screen or input: {type(e).__name__}: {e}"[:300], "task": t[:300]}
                return
            _current = run
        _count_run()
        await _audit("hands-start", {"source": source, "task": redact(t)[:200], "model": s["vision_model"], "limits": run.limits.__dict__})
        run.start()
        _pending = None
        await _finish_watch(run, source)
    except asyncio.CancelledError:
        _last = {"state": "stopped", "status": "cancelled", "summary": "Cancelled before it started.", "task": t[:300]}
    finally:
        _pending = None


async def _confirm_step(cmd, verdict) -> bool:
    """A line the gate wants a person to confirm (Alt+F4, a send, a delete ...). Tier 3, one minute, default no."""
    line = redact(getattr(cmd, "as_written", str(cmd)))[:140]
    why = redact(getattr(verdict, "reason", ""))[:200]
    return await _approve(ACTION_STEP, f"Hands wants to: {line}. Why it asks: {why}", "hands", 60.0)


async def _finish_watch(run: HandsRun, source: str) -> None:
    global _last
    await run.wait()
    snap = run.snapshot()
    snap.pop("events", None)
    _last = snap
    await _audit("hands-end", {"state": run.state, "status": run.status, "actions": run.actions, "turns": run.turns, "summary": redact(run.summary)[:200], "error": run.error})
    await _push("Jazper finished on your PC" if run.state == "done" else "Jazper stopped on your PC", "Open the app to see how it went.")


def _withdrawn() -> None:
    global _pending, _last
    _last = {"state": "stopped", "status": "cancelled", "summary": "Cancelled before it started.", "task": (_pending or {}).get("task", "")}
    _pending = None


def stop(reason: str = "stopped by you") -> bool:
    """Stop the running task, or withdraw a start that is still waiting for approval."""
    run = current()
    if not run:
        if _pending_task and not _pending_task.done():
            _pending_task.cancel()
            _withdrawn()
            return True
        return False
    run.stop(reason)
    return True


def stop_all_for_shutdown() -> None:
    stop("the backend is shutting down")
