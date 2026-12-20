"""Jazper's web agent: reads a real browser page as text (numbered buttons, links and fields), decides the next step with the chat model,
and talks with the founder while it works. It opens a VISIBLE Chrome on the PC (its own profile, so logins stay), never types card numbers,
PINs or passwords, and stops to ask before anything final (paying, booking, sending).

Page text goes to the same chat model the founder already talks to; no screenshots are taken.
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PROFILE = ROOT / "storage" / "browser-profiles" / "jasper-web"
MAX_STEPS = 60

SYSTEM = """You are Jazper's web agent. You control a real Chrome browser for the founder, step by step, and you talk to them like a capable personal assistant.
Each turn you get the current page (URL, title, numbered interactive elements, visible text) and must reply with ONE JSON object, nothing else:
  {"say": "short line for the founder (what you are doing / found)", "action": {...}}
Actions:
  {"do":"goto","url":"https://..."}                     open a web address
  {"do":"click","i":12}                                 click element number 12
  {"do":"type","i":5,"text":"...","enter":true}         type into a field (enter=true presses Enter)
  {"do":"select","i":7,"value":"option text"}           choose an option in a dropdown
  {"do":"press","key":"Enter"}   {"do":"scroll","dy":600}   {"do":"back"}   {"do":"wait","ms":1500}
  {"do":"ask","question":"..."}                         ask the founder something you need (city, which movie, which time, which seats, phone/OTP they choose to give...)
  {"do":"done","summary":"..."}                         finished: give the answer or result (be specific: names, times, prices)
Rules:
- Work toward the founder's goal efficiently. Prefer clicking visible items over guessing URLs. Dismiss cookie/popup banners.
- When you reach options the founder should choose between (movies, theatres, showtimes, seats, prices), summarise the best few and use ask. Recommend one ("best seats: middle rows, centre") with a reason.
- If a city/location is needed and the founder did not say it, ask. If the site offers "detect my location" and they asked for their location, you may try it.
- NEVER type card numbers, CVV, bank/UPI PINs, or passwords, and never press a final Pay / Place order / Confirm booking button. At that point use ask: tell them the total and say you are stopping before payment so they can pay themselves (or tell you to continue if no payment is needed).
- Logging in or an OTP: use ask to request the phone number/OTP from the founder; type only what they give you.
- A popup that asks for a preference (format 2D/3D, language, filters): if the founder did not say, pick the plain common default (e.g. 2D, or Select all) and CLOSE it/apply it in the same or next step; never click Close repeatedly. If a click had no effect twice, change approach (different element, type + Enter, scroll) or ask.
- A city picker: type the city into its search field and click the matching result, or click the city tile.
- Keep "say" to one short sentence. Never invent page content; use only what the page shows. If stuck for 3 steps, use ask or done explaining what blocked you."""


class WebSession:
    def __init__(self, goal: str):
        self.goal = goal
        self.events: asyncio.Queue = asyncio.Queue()
        self.state = "starting"          # starting | running | asking | done | stopped | failed
        self.answer_fut: asyncio.Future | None = None
        self.proc: subprocess.Popen | None = None
        self._rid = 0
        self._lock = threading.Lock()
        self.task: asyncio.Task | None = None
        self.history: list[dict] = []
        self.answers: list[str] = []
        self.steps = 0
        self.started = time.time()
        self.finished = 0.0
        self.last_url = ""

    # ---- worker process ----
    def _start_worker(self) -> None:
        self.proc = subprocess.Popen([sys.executable, str(Path(__file__).with_name("worker.py")), str(PROFILE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1)
        line = self.proc.stdout.readline()
        msg = json.loads(line) if line else {"ok": False, "error": "browser worker did not start"}
        if not msg.get("ok"):
            raise RuntimeError(msg.get("error", "browser worker failed"))

    def _call(self, cmd: str, **kw):
        with self._lock:
            self._rid += 1
            self.proc.stdin.write(json.dumps({"id": self._rid, "cmd": cmd, **kw}) + "\n")
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("the browser closed")
        msg = json.loads(line)
        if not msg.get("ok"):
            raise RuntimeError(msg.get("error", "browser error"))
        return msg.get("data")

    async def call(self, cmd: str, **kw):
        return await asyncio.to_thread(self._call, cmd, **kw)

    # ---- conversation ----
    def say(self, text: str) -> None:
        self.events.put_nowait({"say": text})

    async def answer(self, text: str) -> bool:
        if self.state == "asking" and self.answer_fut and not self.answer_fut.done():
            self.answer_fut.set_result(text)
            return True
        return False

    async def stop(self, reason: str = "stopped") -> None:
        self.state = "stopped"
        if self.answer_fut and not self.answer_fut.done():
            self.answer_fut.cancel()
        if self.task and not self.task.done():
            self.task.cancel()
        await self._close()
        self.events.put_nowait({"end": reason})

    async def _close(self) -> None:
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.write(json.dumps({"id": 0, "cmd": "close"}) + "\n")
                p.stdin.flush()
                await asyncio.to_thread(p.wait, 6)
            except Exception:  # noqa: BLE001
                p.kill()

    # ---- the loop ----
    def _render(self, snap: dict) -> str:
        els = "\n".join(f'[{e["i"]}] {e["t"]}: {e["l"]}' + (f' (value: {e["v"]})' if e.get("v") else "") + (f' options: {e["opts"]}' if e.get("opts") else "")
                        + (" [disabled]" if e.get("disabled") else "") + (" [below]" if e.get("off") else "") for e in snap["elements"])
        recent = "\n".join(f'- {h["say"]} -> {h["act"]}' for h in self.history[-6:])
        known = "\n".join(self.answers[-8:])
        return (f"GOAL: {self.goal}\n\nWHAT THE FOUNDER ALREADY TOLD YOU (use it, never ask again):\n{known or '(nothing yet)'}\n\nRecent steps:\n{recent or '(none yet)'}\n\nPAGE: {snap['title']}\nURL: {snap['url']}\nscroll {snap['scrollY']}/{snap['height']}\n\n"
                f"{'A POPUP IS OPEN: only its elements are listed; deal with it first (pick/search the option it asks for, or close it).' + chr(10) if snap.get('modal') else ''}ELEMENTS:\n{els or '(none)'}\n\nVISIBLE TEXT:\n{snap['text'][:2600]}")

    @staticmethod
    def _blocked(snap: dict) -> str:
        t = ((snap.get("title") or "") + " " + (snap.get("text") or "")[:400]).lower()
        if "you have been blocked" in t or "attention required" in t or "access denied" in t:
            host = (snap.get("url") or "").split("/")[2] if "//" in (snap.get("url") or "") else "That site"
            return f"{host} is blocking my automated browser (a security check)."
        return ""

    async def _decide(self, user: str) -> dict:
        from core.llm.registry import get_router
        from core.llm.types import LLMRequest
        router = await get_router()
        req = LLMRequest(messages=[{"role": "user", "content": user}], system=SYSTEM, tier="standard", max_tokens=500, temperature=0.2, reasoning="low")
        res = await router.complete(req)
        text = res.text.strip()
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise ValueError("the model did not answer with a step")
        return json.loads(m.group(0))

    async def run(self) -> None:
        try:
            self.say("Opening the browser on your PC…")
            await asyncio.to_thread(self._start_worker)
            self.state = "running"
            first = await self._decide(f"GOAL: {self.goal}\n\nThe browser is empty (about:blank). Choose the first step (usually goto).")
            await self._act(first)
            fails = 0
            empties = 0
            while self.state in ("running", "asking") and self.steps < MAX_STEPS:
                if self.state != "running":
                    break
                snap = await self.call("snapshot")
                self.last_url = snap["url"]
                blocked = self._blocked(snap)
                if blocked:
                    self.state = "done"
                    self.events.put_nowait({"say": f"{blocked} I will not try to get around it. Want me to look for the same information somewhere else (a Google search, another site)?"})
                    self.events.put_nowait({"end": "blocked"})
                    break
                try:
                    if not snap["elements"] and empties < 4:
                        empties += 1                      # still loading: look again instead of asking the model
                        await asyncio.sleep(2)
                        continue
                    empties = 0
                    rendered = self._render(snap)
                    keys = [h["act"] for h in self.history[-3:]]
                    if len(keys) == 3 and len(set(keys)) == 1:
                        rendered += "\n\nWARNING: your last 3 steps were identical and did not get you further. Do something DIFFERENT now, or ask the founder."
                    try:
                        (ROOT / "storage" / "logs" / "webagent-last.txt").write_text(rendered, encoding="utf-8")   # the last page the agent saw (debugging)
                    except OSError:
                        pass
                    step = await self._decide(rendered)
                    fails = 0
                except Exception as e:  # noqa: BLE001
                    fails += 1
                    if fails >= 3:
                        raise RuntimeError(f"the model could not decide: {e}")
                    continue
                await self._act(step)
            if self.state == "running":
                self.state = "done"
                self.events.put_nowait({"say": "I reached my step limit; tell me what to do next."})
                self.events.put_nowait({"end": "limit"})
        except asyncio.CancelledError:
            pass
        except Exception as e:  # noqa: BLE001
            self.state = "failed"
            self.events.put_nowait({"say": f"I had a problem: {str(e)[:160]}"})
            self.events.put_nowait({"end": "failed"})
        finally:
            self.finished = time.time()
            if self.state in ("done", "failed", "stopped"):
                await self._close()

    async def _act(self, step: dict) -> None:
        say = str(step.get("say") or "").strip()
        a = step.get("action") or {}
        do = a.get("do")
        self.steps += 1
        if say:
            self.say(say)
        self.history.append({"say": say[:100], "act": json.dumps(a)[:120]})
        try:
            if do == "goto":
                url = str(a.get("url", ""))
                if not re.match(r"^https?://", url):
                    raise ValueError("only http(s) addresses")
                await self.call("open", url=url)
            elif do == "click":
                await self.call("click", i=int(a["i"]))
            elif do == "type":
                await self.call("type", i=int(a["i"]), text=str(a.get("text", ""))[:200], enter=bool(a.get("enter")))
            elif do == "select":
                await self.call("select", i=int(a["i"]), value=str(a.get("value", "")))
            elif do == "press":
                await self.call("press", key=str(a.get("key", "Enter")))
            elif do == "scroll":
                await self.call("scroll", dy=int(a.get("dy", 600)))
            elif do == "back":
                await self.call("back")
            elif do == "wait":
                await self.call("wait", ms=int(a.get("ms", 1200)))
            elif do == "ask":
                q = str(a.get("question", "")).strip() or "What would you like me to do next?"
                self.state = "asking"
                self.answer_fut = asyncio.get_running_loop().create_future()
                self.events.put_nowait({"ask": q})
                reply = await asyncio.wait_for(self.answer_fut, 1800)
                self.state = "running"
                self.history.append({"say": "you answered", "act": reply[:160]})
                self.answers.append(f"Q: {q[:120]} -> A: {reply[:160]}")
            elif do == "done":
                self.state = "done"
                self.events.put_nowait({"say": str(a.get("summary", "Done."))})
                self.events.put_nowait({"end": "done"})
            else:
                self.history[-1]["act"] += " (not a valid action)"
        except asyncio.TimeoutError:
            self.state = "stopped"
            self.events.put_nowait({"say": "No answer for 30 minutes, so I stopped."})
            self.events.put_nowait({"end": "timeout"})
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            self.history[-1]["act"] += f" -> FAILED: {str(e)[:100]}"
            self.say(f"(that did not work: {str(e)[:80]}; trying another way)")


_session: WebSession | None = None


def current() -> WebSession | None:
    return _session if _session and _session.state in ("starting", "running", "asking") else None


async def start(goal: str) -> WebSession:
    global _session
    if current():
        await _session.stop("replaced by a new task")
    _session = WebSession(goal)
    _session.task = asyncio.create_task(_session.run())
    return _session


async def stream(session: WebSession, answer: str | None = None):
    """Chat events for what the session does until it needs the founder (a question) or ends. `answer` replies to a pending question first."""
    if answer is not None:
        if not await session.answer(answer):
            yield {"delta": "I was not waiting for an answer."}
            return
    deadline = time.time() + 600
    while time.time() < deadline:
        try:
            ev = await asyncio.wait_for(session.events.get(), 5)
        except asyncio.TimeoutError:
            if session.state not in ("starting", "running"):
                return
            continue
        if "say" in ev:
            yield {"delta": ev["say"] + "\n\n"}
        elif "ask" in ev:
            yield {"delta": "**" + ev["ask"] + "**"}
            return
        elif "end" in ev:
            return
    yield {"delta": "\n\n(Still working; ask me for an update any time.)"}
