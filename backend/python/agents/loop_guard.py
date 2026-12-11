"""Loop guard for the tool loop: stop a bot repeating the same call or ping-ponging between tools.

Adapted from OpenJarvis (Apache-2.0), src/openjarvis/agents/loop_guard.py, with changes for Jazper:
  * canonical JSON arguments (key order never changes the hash)
  * one guard per request via a context variable (delegated bots share it, so A -> B -> A is caught)
  * fails open: a guard error must never break a reply
  * no Rust bridge, no event bus, no context compression (not needed at our round counts)
See docs/openjarvis-adoption/A1-loop-guard.md and docs/COPIED_FROM_OPENJARVIS.md.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import os
from collections import deque
from dataclasses import dataclass

log = logging.getLogger("jasper.loopguard")

# Tools that are meant to be polled (status checks) get a larger per-tool budget.
POLLING_TOOLS = frozenset({"feature_status", "system_status", "llm_status", "read_logs", "alerts", "slo"})


@dataclass
class Config:
    max_identical: int = 3      # the 3rd identical call warns, the 4th is blocked
    ping_pong_window: int = 6   # A-B-A-B (period 2) and A-B-C-A-B-C (period 3) need at most 6 calls
    tool_budget: int = 8        # calls to one ordinary tool in one request
    poll_budget: int = 12       # calls to one polling tool


@dataclass
class Verdict:
    action: str = "ok"          # ok | warn | block
    reason: str = ""

    @property
    def blocked(self) -> bool:
        return self.action == "block"


def enabled() -> bool:
    return os.getenv("LOOPGUARD_ENABLED", "1").strip().lower() not in ("0", "false", "off", "no")


def _canon(args) -> str:
    try:
        return json.dumps(args, sort_keys=True, default=str, separators=(",", ":"))
    except Exception:
        return str(args)


class LoopGuard:
    def __init__(self, cfg: Config | None = None):
        self.cfg = cfg or Config()
        self._calls: dict[str, int] = {}
        self._per_tool: dict[str, int] = {}
        self._seq: deque[str] = deque(maxlen=self.cfg.ping_pong_window)
        self._warned: set[str] = set()
        self.triggered: list[str] = []   # reasons, for the trace

    def check(self, tool: str, args) -> Verdict:
        """Call once before every tool run. Never raises."""
        try:
            return self._check(tool, args)
        except Exception as e:  # fail open
            log.warning("loop guard error ignored: %s", e)
            return Verdict()

    def _check(self, tool: str, args) -> Verdict:
        h = hashlib.sha256(f"{tool}:{_canon(args)}".encode()).hexdigest()[:16]
        self._calls[h] = n = self._calls.get(h, 0) + 1
        self._per_tool[tool] = per = self._per_tool.get(tool, 0) + 1
        self._seq.append(tool)

        if n > self.cfg.max_identical:
            return self._hit(f"identical:{h}", f"'{tool}' was called {n} times with the same arguments", force=True)
        if n == self.cfg.max_identical:
            return self._warn(f"identical:{h}", f"you already called '{tool}' {n - 1} times with these exact arguments")
        budget = self.cfg.poll_budget if tool in POLLING_TOOLS else self.cfg.tool_budget
        if per > budget:
            return self._hit(f"budget:{tool}", f"'{tool}' was used {per} times in one request (limit {budget})", force=False)
        if self._ping_pong():
            return self._hit("pingpong", "the same tools keep alternating without progress", force=False)
        return Verdict()

    def _warn(self, key: str, reason: str) -> Verdict:
        self._warned.add(key)
        self.triggered.append("warn:" + reason)
        return Verdict("warn", reason)

    def _hit(self, key: str, reason: str, force: bool) -> Verdict:
        """First detection of a cycle only warns; a repeat (or a call past the identical limit) blocks."""
        if not force and key not in self._warned:
            return self._warn(key, reason)
        self.triggered.append("block:" + reason)
        return Verdict("block", reason)

    def _ping_pong(self) -> bool:
        seq = list(self._seq)
        for period in (2, 3):
            if len(seq) >= period * 2:
                tail = seq[-period * 2:]
                if len(set(tail)) > 1 and all(tail[i] == tail[i % period] for i in range(len(tail))):
                    return True
        return False


_holder: contextvars.ContextVar[LoopGuard | None] = contextvars.ContextVar("loop_guard", default=None)


def begin() -> contextvars.Token:
    """Start a guard for this request (like untrusted.begin). Nested bots inherit it through the context."""
    return _holder.set(LoopGuard() if enabled() else None)


def end(token: contextvars.Token) -> None:
    _holder.reset(token)


def current() -> LoopGuard | None:
    return _holder.get()


def check(tool: str, args) -> Verdict:
    g = _holder.get()
    return g.check(tool, args) if g else Verdict()


def warn_text(v: Verdict) -> str:
    return f"error: loop warning - {v.reason}. Do not repeat it: change the approach, use a different tool or arguments, or answer with what you already have."


def stop_text(v: Verdict) -> str:
    return f"I stopped because {v.reason}, so another try would not change the result. Tell me what to do differently and I will take it from there."
