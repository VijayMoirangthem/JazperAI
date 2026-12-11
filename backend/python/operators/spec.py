"""Operator spec: a small TOML file describing one scheduled helper. Strict: unknown keys, bad types and oversized values are rejected.

Idea from OpenJarvis operators/ (TOML-defined scheduled agents with persisted state); schema and limits are ours.
See docs/openjarvis-adoption/C5-operators.md.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field

MAX_FILE = 8000
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
_KEY = re.compile(r"^[a-z][a-z0-9_]{0,29}$")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
TOP = {"id", "name", "enabled", "schedule", "agent", "deliver", "timeout_s", "state_keys"}
SCHED = {"interval_minutes", "cron"}
AGENT = {"bot", "prompt"}


class SpecError(ValueError):
    pass


@dataclass(frozen=True)
class Spec:
    id: str
    name: str
    enabled: bool
    interval_minutes: int | None
    cron: str | None
    bot: str
    prompt: str
    deliver: str = "none"
    timeout_s: int = 120
    state_keys: tuple[str, ...] = field(default_factory=tuple)

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "enabled": self.enabled, "schedule": f"every {self.interval_minutes} min" if self.interval_minutes else f"cron {self.cron}",
                "bot": self.bot, "deliver": self.deliver}


def _need(d: dict, key: str, typ, what: str):
    v = d.get(key)
    if not isinstance(v, typ) or isinstance(v, bool) and typ is int:
        raise SpecError(f"{what} must be {typ.__name__}")
    return v


def parse(text: str) -> Spec:
    if not isinstance(text, str) or not text.strip():
        raise SpecError("empty file")
    if len(text) > MAX_FILE:
        raise SpecError("file too large")
    try:
        d = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise SpecError(f"not valid TOML: {str(e)[:80]}") from None
    extra = set(d) - TOP
    if extra:
        raise SpecError(f"unknown key(s): {', '.join(sorted(extra))[:80]}")
    oid = _need(d, "id", str, "id")
    if not _ID.match(oid):
        raise SpecError("id must be kebab-case (a-z, 0-9, -)")
    name = _need(d, "name", str, "name").strip()
    if not name or len(name) > 80:
        raise SpecError("name must be 1-80 characters")
    enabled = d.get("enabled", False)
    if not isinstance(enabled, bool):
        raise SpecError("enabled must be true or false")
    sched = _need(d, "schedule", dict, "schedule")
    if set(sched) - SCHED or len(sched) != 1:
        raise SpecError("schedule needs exactly one of interval_minutes or cron")
    interval = cron = None
    if "interval_minutes" in sched:
        interval = sched["interval_minutes"]
        if not isinstance(interval, int) or isinstance(interval, bool) or not 5 <= interval <= 10080:
            raise SpecError("interval_minutes must be a whole number from 5 to 10080")
    else:
        cron = sched["cron"]
        if not isinstance(cron, str) or len(cron.split()) != 5:
            raise SpecError("cron must be 5 fields, e.g. '30 7 * * *'")
        try:
            from apscheduler.triggers.cron import CronTrigger
            CronTrigger.from_crontab(cron)
        except Exception:  # noqa: BLE001
            raise SpecError("cron expression is not valid") from None
    agent = _need(d, "agent", dict, "agent")
    if set(agent) - AGENT:
        raise SpecError(f"unknown agent key(s): {', '.join(sorted(set(agent) - AGENT))[:60]}")
    bot = _need(agent, "bot", str, "agent.bot")
    if not _SLUG.match(bot):
        raise SpecError("agent.bot is not a valid bot name")
    prompt = _need(agent, "prompt", str, "agent.prompt").strip()
    if not 10 <= len(prompt) <= 2000:
        raise SpecError("agent.prompt must be 10-2000 characters")
    deliver = d.get("deliver", "none")
    if deliver not in ("none", "phone"):
        raise SpecError("deliver must be none or phone")
    timeout = d.get("timeout_s", 120)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 10 <= timeout <= 600:
        raise SpecError("timeout_s must be 10-600")
    keys = d.get("state_keys", [])
    if not isinstance(keys, list) or len(keys) > 8 or not all(isinstance(k, str) and _KEY.match(k) for k in keys):
        raise SpecError("state_keys: up to 8 names like last_seen_count")
    return Spec(id=oid, name=name, enabled=enabled, interval_minutes=interval, cron=cron, bot=bot, prompt=prompt, deliver=deliver, timeout_s=timeout, state_keys=tuple(dict.fromkeys(keys)))
