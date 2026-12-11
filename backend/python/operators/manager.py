"""Find operator files, validate them, and keep the scheduler in step with them. A bad file is reported and skipped; the rest keep running."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from operators import runner, store
from operators.spec import Spec, SpecError, parse

log = logging.getLogger("jasper.operators")
ROOT = Path(__file__).resolve().parents[3]
DIR = ROOT / "config" / "operators"
JOB_PREFIX = "__op_"
MAX_FILES = 50
_specs: dict[str, Spec] = {}
_errors: dict[str, str] = {}


def load(directory: Path | None = None) -> tuple[dict[str, Spec], dict[str, str]]:
    d = Path(directory or DIR)
    specs: dict[str, Spec] = {}
    errors: dict[str, str] = {}
    for p in sorted(d.glob("*.toml"))[:MAX_FILES] if d.is_dir() else []:
        try:
            s = parse(p.read_text(encoding="utf-8"))
            if s.id in specs:
                raise SpecError(f"id {s.id} is already used by another file")
            specs[s.id] = s
        except (SpecError, OSError, UnicodeDecodeError) as e:
            errors[p.name] = str(e)[:160]
    return specs, errors


async def notify_phone(title: str, body: str) -> None:
    try:
        from core import push
        from memory.db import aio
        try:
            await aio.execute("INSERT INTO notifications (title, body, type) VALUES ($1, $2, $3)", title, body[:240], "info")
        except Exception:  # noqa: BLE001
            log.info("operator notification row failed", exc_info=True)
        await push.send(title, body[:140], {"type": "operator"})
    except Exception:  # noqa: BLE001
        log.warning("operator notice failed", exc_info=True)


async def _run_bot(slug: str, text: str) -> str:
    from agents import jasper_tools
    return await jasper_tools.run_bot(slug, text, "operator")


async def tick(op_id: str) -> None:
    spec = _specs.get(op_id)
    if spec and spec.enabled:
        await runner.run_once(spec, _run_bot, notify_phone)


def reconcile(scheduler, directory: Path | None = None) -> dict:
    """Make the scheduler match the files: add/replace jobs for enabled operators, remove jobs for deleted/disabled ones."""
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger
    global _specs, _errors
    specs, errors = load(directory)
    _specs, _errors = specs, errors
    wanted = {f"{JOB_PREFIX}{i}__": s for i, s in specs.items() if s.enabled}
    for job in list(scheduler.get_jobs()):
        if job.id.startswith(JOB_PREFIX) and job.id not in wanted:
            scheduler.remove_job(job.id)
    for jid, s in wanted.items():
        trig = IntervalTrigger(minutes=s.interval_minutes) if s.interval_minutes else CronTrigger.from_crontab(s.cron)
        scheduler.add_job(tick, trig, args=[s.id], id=jid, name=f"Operator: {s.name}", replace_existing=True, misfire_grace_time=300, max_instances=1, coalesce=True)
    return {"loaded": len(specs), "scheduled": len(wanted), "rejected": errors}


def listing() -> list[dict]:
    out = []
    for s in _specs.values():
        o = store.get(s.id)
        runs = store.last_runs(s.id, 1)
        out.append({**s.public(), "paused": bool(o["paused"]), "paused_reason": o["paused_reason"], "failures": o["failures"], "last_run": runs[0] if runs else None})
    out += [{"id": f, "name": f, "enabled": False, "error": e} for f, e in _errors.items()]
    return out


async def run_now(op_id: str) -> dict:
    s = _specs.get(op_id)
    if not s:
        return {"ok": False, "error": "no such operator"}
    return await runner.run_once(s, _run_bot, notify_phone, force=True)


def pause(op_id: str, paused: bool) -> bool:
    if op_id not in _specs:
        return False
    store.set_paused(op_id, paused, "paused from the phone" if paused else "")
    return True
