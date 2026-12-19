"""One Jazper Hands run: capture the screen, plan with a cloud vision model, gate every line, act, stop on request.

Everything the run needs is injected so tests can use a fake screen, a fake model and a dry-run input backend. `service.py` decides
WHETHER a run may start (switch, consent, approval, limits); this module only runs it and keeps its state for the UI.

States: starting -> running -> (done | stopped | failed). A run waiting on a person's answer shows `awaiting` on top of `running`.
"""
from __future__ import annotations

import asyncio
import re
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

from . import instant, winfocus
from .act import opener, uia
from .act.executor import ExecResult, Executor
from .brain import Brain, BrainConfig
from .capture.capturer import Capturer
from .capture.gate import ChangeGate
from .capture.ring import FrameRing
from .clock import ActionTiming, SessionClock
from .commands import Command, parse_line
from .safety import KillSwitch, SafetyGate
from .tasks import TaskStore
from .telemetry import Telemetry

TERMINAL = ("done", "stopped", "failed")


@dataclass
class Limits:
    max_turns: int = 12
    max_seconds: float = 180.0
    max_actions: int = 40
    fps: float = 4.0
    max_edge: int = 1280
    jpeg_quality: int = 70
    change_threshold: float = 3.0
    heartbeat_s: float = 1.5
    ring_size: int = 8


class HandsBrain(Brain):
    """The copied loop, told which Windows app is in front so the founder's per-app notes (hands/app_notes.py) reach the model."""

    foreground = staticmethod(winfocus.foreground)
    focus_reader = None          # act/uia.FocusReader while a live run is going
    FOCUS_LAG_S = 0.3            # a focus reading counts once it is this much newer than the last line that moved focus

    def client_focus(self):
        """The element with keyboard focus (Windows UI Automation), or None when unknown or possibly out of date: the gate then asks."""
        r = self.focus_reader
        return r.newest(after=self._focus_moved_t + self.FOCUS_LAG_S) if r else None

    def notes_app(self) -> str | None:
        proc = (self.foreground().process or "").lower().removesuffix(".exe")
        return proc or None


class GuardedExecutor:
    """The executor the loop sees: counts actions, and refuses any input while a never-capture window is in front.

    A refusal stops the whole run (the loop treats a refused mutating line as a stop), so nothing is typed into a bank, a password manager or
    one of Jazper's own approval screens, however the model got there.
    """

    def __init__(self, inner: Executor, run: "HandsRun"):
        self._inner, self._run = inner, run

    def __getattr__(self, name: str):
        return getattr(self._inner, name)

    async def execute(self, cmd: Command, frame) -> ExecResult:
        run = self._run
        if run.actions >= run.limits.max_actions:
            run.killswitch.trigger(f"the limit of {run.limits.max_actions} actions was reached")
            return ExecResult(cmd, error="action limit reached")
        why = None if getattr(cmd, "verb", "") == "open" else run.blocked_now()   # `open` launches a named app/link and types into nothing: it is also how the run leaves a blocked window
        if why:
            run.killswitch.trigger(f"stopped: {why}")
            return ExecResult(cmd, error=f"refused: {why}")
        res = await self._inner.execute(cmd, frame)
        if res.injected or res.events:
            run.actions += 1
        return res


class HandsRun:
    def __init__(
        self,
        task: str,
        *,
        provider,
        decider,
        capture_backend,
        display,
        input_backend,
        confirm: Callable[[Command, Any], Awaitable[bool]] | None,
        runs_dir: str | Path,
        tasks_db: str | Path = ":memory:",
        limits: Limits | None = None,
        live: bool = True,
        monitor: bool = True,
        foreground: Callable[[], winfocus.Foreground] = winfocus.foreground,
        extra_titles: tuple[str, ...] = (),
        on_change: Callable[["HandsRun"], None] | None = None,
        platform: str = "windows",
        front_app=None,
        app_notes=None,
        use_uia: bool = True,
    ):
        self.task = task
        self.limits = limits or Limits()
        self.live = live
        self.state = "starting"
        self.summary = ""
        self.error: str | None = None
        self.status = ""  # the loop's own result status (done | unverified | max_turns | ...)
        self.actions = 0
        self.turns = 0
        self.events: deque[dict] = deque(maxlen=300)
        self.awaiting: dict | None = None
        self.started = time.time()
        self.ended: float | None = None
        self._on_change = on_change
        self._foreground, self._extra_titles = foreground, extra_titles
        self._provider, self._decider = provider, decider
        self._capture_backend, self._display, self._input_backend = capture_backend, display, input_backend
        self._confirm, self._runs_dir, self._tasks_db = confirm, runs_dir, tasks_db
        self._monitor_on = monitor
        self._use_uia = use_uia
        self.focus_reader = None
        self._platform, self._front_app, self._app_notes = platform, front_app, app_notes
        self.clock = SessionClock()
        self.killswitch = KillSwitch()
        self.telemetry: Telemetry | None = None
        self.brain: Brain | None = None
        self.capturer: Capturer | None = None
        self.ring = FrameRing(self.limits.ring_size)
        self._input_monitor = None
        self._task: asyncio.Task | None = None
        self._blocked_since: float | None = None

    # ---- what the UI reads ----
    @property
    def session_id(self) -> str:
        return self.telemetry.session_id if self.telemetry else ""

    @property
    def finished(self) -> bool:
        return self.state in TERMINAL

    def snapshot(self) -> dict:
        return {"id": self.session_id, "task": self.task[:300], "state": self.state, "status": self.status, "summary": self.summary[:500],
                "error": self.error, "actions": self.actions, "turns": self.turns, "live": self.live, "started": self.started, "ended": self.ended,
                "awaiting": self.awaiting, "events": list(self.events)[-40:], "limits": self.limits.__dict__}

    def thumbnail(self) -> bytes | None:
        """The newest screen frame as the model sees it (JPEG), for the approval card. Never stored."""
        f = self.ring.newest()
        return f.jpeg if f else None

    def _emit(self, kind: str, text: str, **extra: Any) -> None:
        self.events.append({"t": round(self.clock.now(), 2), "kind": kind, "text": text[:300], **extra})
        if self.telemetry:
            self.telemetry.event("hands_" + kind, text=text[:300], **extra)
        self._changed()

    def _changed(self) -> None:
        if self._on_change:
            try:
                self._on_change(self)
            except Exception:  # noqa: BLE001 - a listener must never break the run
                pass

    # ---- sensitive windows ----
    def blocked_now(self) -> str | None:
        return winfocus.blocked_reason(self._foreground(), extra_titles=self._extra_titles)

    def _frames_held(self) -> tuple[str, float] | None:
        why = self.blocked_now()
        if why is None:
            self._blocked_since = None
            return None
        if self._blocked_since is None:
            self._blocked_since = self.clock.now()
            self._emit("blocked", f"waiting: {why}")
        return (why, self._blocked_since)

    # ---- control ----
    def stop(self, reason: str = "stopped by you") -> None:
        """Safe from any thread. Blocks new input at once and lets go of anything held."""
        self.killswitch.trigger(reason)
        try:
            if self.brain:
                self.brain.executor.release_all()
        except Exception:  # noqa: BLE001
            pass

    def start(self) -> asyncio.Task:
        self._task = asyncio.get_running_loop().create_task(self._main())
        return self._task

    async def wait(self) -> None:
        if self._task:
            await asyncio.gather(self._task, return_exceptions=True)

    # ---- the run ----
    async def _confirm_via_ui(self, cmd: Command, verdict) -> bool:
        if self._confirm is None or self.killswitch.stopped:
            return False
        self.awaiting = {"line": cmd.as_written[:200], "reason": getattr(verdict, "reason", "")[:300]}
        self._emit("confirm", f"asking you: {cmd.as_written[:120]} ({self.awaiting['reason']})")
        try:
            ok = bool(await self._confirm(cmd, verdict))
        except Exception as e:  # noqa: BLE001 - an approval path that fails means "no"
            self._emit("confirm_failed", f"approval failed, treated as no: {type(e).__name__}")
            ok = False
        finally:
            self.awaiting = None
        self._emit("confirm_result", "approved" if ok else "declined")
        return ok

    async def _main(self) -> None:
        loop = asyncio.get_running_loop()
        try:
            self.telemetry = Telemetry(self._runs_dir, self.clock)
            self.telemetry.event("session", task_chars=len(self.task), live=self.live, provider=getattr(self._provider, "name", "?"),
                                 decider=getattr(self._decider, "name", "?"), limits=self.limits.__dict__)
            tasks = TaskStore(self._tasks_db, session=self.telemetry.session_id)
            executor = Executor(self._input_backend, self.clock, self.killswitch, live=self.live)
            guarded = GuardedExecutor(executor, self)

            def capture_lost() -> None:
                self.killswitch.trigger("screen capture failed")
                loop.call_soon_threadsafe(executor.release_all)

            lim = self.limits
            self.capturer = Capturer(self._capture_backend, self._display, self.clock, self.ring, fps=lim.fps, max_edge=lim.max_edge,
                                     jpeg_quality=lim.jpeg_quality, gate=ChangeGate(lim.change_threshold, lim.heartbeat_s), on_capture_lost=capture_lost)
            gate = SafetyGate(self._decider, mode="mutating", confirm=self._confirm_via_ui, live=self.live, confirmations=True, platform=self._platform)
            cfg = BrainConfig(max_turns=lim.max_turns, max_seconds=lim.max_seconds, dry_run=not self.live, show_events=True, platform=self._platform,
                              app_client=True, draw=False)  # app_client: confirmations go to the UI, not a terminal prompt
            self.brain = HandsBrain(provider=self._provider, decider=self._decider, ring=self.ring, executor=guarded, gate=gate, clock=self.clock,
                               telemetry=self.telemetry, tasks=tasks, killswitch=self.killswitch, printer=lambda m: self._emit("log", m), config=cfg,
                               front_app=self._front_app, frames_held=self._frames_held, app_notes=self._app_notes)
            self.brain.foreground = self._foreground
            if self._monitor_on and self.live:
                from .act.interrupt import UserInputMonitor
                brain = self.brain

                def on_user_input(kind, keycode=None, at=None):
                    loop.call_soon_threadsafe(brain.interrupt, f"user {kind}", keycode, time.monotonic() if at is None else at)

                executor.user_event_count = lambda: brain.takeovers
                self._input_monitor = UserInputMonitor(self.killswitch, on_user_input=on_user_input,
                                                       on_kill=lambda: loop.call_soon_threadsafe(self._emit, "kill", "Esc pressed twice: stopping")).start()
                brain.user_idle = self._input_monitor.idle_for
                if self._input_monitor.error:
                    # No way to see the person's keys means no kill switch and no takeover: refuse rather than act blind.
                    raise RuntimeError(f"the keyboard/mouse watcher could not start ({self._input_monitor.error}); Hands will not act without the Esc-twice stop")
            if self.live:
                executor.opener = opener.open_target
                if self._use_uia:
                    self.focus_reader = uia.FocusReader().start()
                    self.brain.focus_reader = self.focus_reader
            self.capturer.start()
            self.state = "running"
            self._emit("start", "started")
            req = tasks.add(self.task, activate=True)
            self.brain.note_task_id = req.id
            result = await self._recipe() if self.live else None
            intent = None
            if result is None:
                try:
                    intent = instant.match(self.task, platform=self._platform, app=self._foreground().process or None)
                except Exception:  # noqa: BLE001 - a matcher problem means "ask the model"
                    intent = None
                result = await self._instant(intent) if intent else None
            if result is None and self.live:
                await self._open_first()
            if result is None:
                result = await self.brain.run(self.task)
            self.turns, self.status, self.summary = result.turns, result.status, result.summary or ""
            self.error = result.error
            self.state = {"done": "done", "stopped": "stopped"}.get(result.status, "failed" if result.status == "error" else "done")
            if result.status in ("max_turns", "timeout", "stuck", "unverified", "asked"):
                self.state = "done"  # it ended without a verified finish; `status` says why
            self._emit("result", f"{result.status}: {result.summary or result.error or ''}", turns=result.turns, commands=result.commands)
        except asyncio.CancelledError:
            self.state, self.status = "stopped", "stopped"
            self.summary = self.killswitch.reason or "cancelled"
        except Exception as e:  # noqa: BLE001
            self.state, self.status, self.error = "failed", "error", f"{type(e).__name__}: {e}"[:400]
            self._emit("error", self.error)
        finally:
            await self._cleanup()
            self.ended = time.time()
            if self.state == "running":
                self.state = "failed"
            self._changed()

    async def _recipe(self):
        """Everyday tasks that need no model (open apps and sites, search the web, play on YouTube): done directly, instantly."""
        from . import recipes
        from .brain import RunResult
        steps, unknown = recipes.plan(self.task)
        if not steps:
            return None
        done, errors = [], []
        for _kind, target in steps:
            if self.killswitch.stopped:
                break
            try:
                done.append(await asyncio.to_thread(opener.open_target, target))
                self._emit("instant", f"opened {done[-1]}")
            except Exception as e:  # noqa: BLE001
                errors.append(str(e)[:80])
            await asyncio.sleep(0.4)
        if not done:
            return None
        summary = "opened " + ", ".join(done)
        if unknown:
            summary += ". I cannot do this part by myself yet: " + "; ".join(unknown) + " (it needs you, e.g. to log in or pay)"
        return RunResult("done" if not (unknown or errors) else "unverified", summary=summary[:400], turns=0, commands=len(done))

    _LEADING_OPEN = re.compile(r"^\s*(?:please\s+)?(?:open|launch|start)\s+([A-Za-z0-9][\w .+-]{1,30}?)\s*(?:,|\band then\b|\bthen\b|\band\b|$)", re.I)

    async def _open_first(self) -> None:
        """A task that starts with "open Chrome, then ...": open it directly (no model, works even when a sensitive window is in front,
        which would otherwise hold the screen frames), give it a moment to appear, and let the model do the rest."""
        m = self._LEADING_OPEN.match(self.task)
        if not m:
            return
        try:
            shown = await asyncio.to_thread(opener.open_target, m.group(1).strip())
        except Exception:  # noqa: BLE001 - not an app we can open by name: the model handles the task as written
            return
        self._emit("instant", f"opened {shown}")
        await asyncio.sleep(2.5)

    async def _instant(self, intent):
        """A request like "open Notepad" or "scroll down": the same lines, gate and executor as a planned turn, but no model call.
        Returns a RunResult, or None when it cannot run this way (the planner then takes the task)."""
        from .brain import RunResult
        brain = self.brain
        frame = await self.ring.wait_first(timeout=5.0)
        if frame is None:
            return None
        try:
            lines = instant.plan(intent, frame.width, frame.height, None)
            cmds = [parse_line(line, width=frame.width, height=frame.height) for line in lines]
        except instant.InstantError:
            return None
        if not cmds or any(not isinstance(c, Command) for c in cmds):
            return None
        self._emit("instant", f"{intent.kind}: no model needed")
        brain.task = "Direct commands"
        brain._planned_held = set(brain.gate.held)
        with brain.acting():
            try:
                for i, cmd in enumerate(cmds, 1):
                    t = self.clock.now()
                    await brain._dispatch(cmd, ActionTiming(1, i, cmd.raw, frame.t, t, t, t, t), frame)
                    last = brain.timings[-1].extra
                    if brain.interrupted.is_set() or (last.get("verdict") == "deny" and not last.get("soft")):
                        break
            finally:
                await brain._let_go_bounded("direct commands ended")
        failed = [m for m in brain.timings if m.extra.get("error") or m.extra.get("verdict") == "deny"]
        if failed or len(brain.timings) < len(cmds):
            why = (failed[0].extra.get("error") if failed else None) or "stopped by the safety gate"
            return RunResult("stopped", summary=f"it did not run: {why}"[:200], turns=0, commands=len(brain.timings))
        return RunResult("done", summary=f"did it directly: {self.task[:80]}", turns=0, commands=len(cmds))

    async def _cleanup(self) -> None:
        try:
            if self.brain:
                self.brain.executor.release_all()
        except Exception:  # noqa: BLE001
            pass
        for stop in (getattr(self.capturer, "stop", None), getattr(self._input_monitor, "stop", None), getattr(self.focus_reader, "stop", None)):
            try:
                if stop:
                    stop()
            except Exception:  # noqa: BLE001
                pass
        try:
            if self.telemetry:
                self.telemetry.close()
        except Exception:  # noqa: BLE001
            pass
        self.ring_cleared = True
        self.ring = FrameRing(1)  # frames are dropped from memory when the run ends
