"""`python -m hands.smoke`: a whole Hands run on the REAL screen with a scripted model and NO input posted (dry run). Sends nothing anywhere.

Proves capture -> prompt -> parse -> gate -> executor(dry) -> verification works on this PC, and prints the per-stage timings.
"""
from __future__ import annotations

import asyncio
import sys
import tempfile
import time
from pathlib import Path


async def run() -> int:
    from hands._win32 import ensure_dpi_aware
    from hands.act.quartz import DryRunBackend
    from hands.capture.backends import make_backend
    from hands.capture.displays import pick_display
    from hands.decide.fake import FakeDecider
    from hands.providers.fake import FakeProvider
    from hands.session import HandsRun, Limits

    ensure_dpi_aware()
    d = pick_display(0)
    script = f'move {int(d.width_pt) // 2} {int(d.height_pt) // 2}\nclick {int(d.width_pt) // 2} {int(d.height_pt) // 2}\ndone "dry run finished"\n'
    tmp = Path(tempfile.mkdtemp(prefix="hands-smoke-"))
    r = HandsRun("smoke test", provider=FakeProvider(script=script), decider=FakeDecider({"step_done": 0.95}), capture_backend=make_backend("mss"), display=d,
                 input_backend=DryRunBackend(), confirm=None, runs_dir=tmp, limits=Limits(max_seconds=30), live=False, monitor=False)
    t0 = time.perf_counter()
    r.start()
    await r.wait()
    dt = (time.perf_counter() - t0) * 1000
    for e in r.snapshot()["events"]:
        print(f"  [{e['t']:6.2f}] {e['text'][:140]}")
    posted = r.brain.executor._inner.backend.posted if r.brain else []
    print(f"state={r.state} status={r.status} turns={r.turns} events_recorded={len(posted)} total={dt:.0f} ms (real frames, scripted model, nothing injected)")
    return 0 if r.state == "done" and posted else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
