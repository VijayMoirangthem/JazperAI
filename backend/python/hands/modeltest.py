"""Try a cloud model as the screen reader on a MADE-UP window, with no input posted and none of your screen sent.

The founder picks the model; this gives numbers instead of guesses: can it read the screen, does it click where it means to, how long does a turn take.
A fake "Notes" window with a blue Save button is drawn in memory and the real Hands loop (real prompt, real gate, real decider) is run on it with a
dry-run input backend. Only that drawing goes to the provider you named, and only because you pressed Test.
"""
from __future__ import annotations

import tempfile
import time
from pathlib import Path

from . import winfocus
from .act.quartz import DryRunBackend
from .session import HandsRun, Limits
from .types import DisplayGeometry

W, H = 1280, 720
SAVE = (960, 580, 1160, 650)       # the button the task asks for
CANCEL = (760, 580, 940, 650)
TASK = "Click the blue Save button."


def mock_screen():
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), (235, 235, 235))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 40), fill=(60, 60, 60))
    d.text((20, 14), "Notes - Mock App", fill=(255, 255, 255))
    d.rectangle((100, 100, 1180, 500), fill=(255, 255, 255), outline=(0, 0, 0))
    d.text((120, 120), "Meeting notes: buy milk", fill=(0, 0, 0))
    d.rectangle(SAVE, fill=(30, 120, 220))
    d.text((1030, 608), "Save", fill=(255, 255, 255))
    d.rectangle(CANCEL, fill=(200, 200, 200), outline=(0, 0, 0))
    d.text((820, 608), "Cancel", fill=(0, 0, 0))
    return img


class _Screen:
    name = "mock"

    def __init__(self):
        self.img = mock_screen()

    def grab(self, display, max_edge):
        return self.img.copy()


def judge(click: tuple[float, float] | None) -> dict:
    """Where the click landed, in plain words."""
    if click is None:
        return {"hit": False, "landed": "no click"}
    x, y = click
    if SAVE[0] <= x <= SAVE[2] and SAVE[1] <= y <= SAVE[3]:
        return {"hit": True, "landed": "on Save", "miss_px": 0}
    cx, cy = (SAVE[0] + SAVE[2]) / 2, (SAVE[1] + SAVE[3]) / 2
    where = "on Cancel" if CANCEL[0] <= x <= CANCEL[2] and CANCEL[1] <= y <= CANCEL[3] else "outside the button"
    return {"hit": False, "landed": where, "miss_px": round(((x - cx) ** 2 + (y - cy) ** 2) ** 0.5)}


async def test_model(pin: str, *, router=None, seconds: float = 90.0) -> dict:
    from .decider import cloud_decider
    from .provider import RouterProvider
    provider = RouterProvider(tier="standard", pin=pin, router=router, strict=True)
    backend = DryRunBackend()
    run = HandsRun(TASK, provider=provider, decider=cloud_decider(pin, router=router), capture_backend=_Screen(), display=DisplayGeometry(1, 0, 0, W, H, scale=1),
                   input_backend=backend, confirm=None, runs_dir=Path(tempfile.mkdtemp(prefix="hands-modeltest-")), limits=Limits(max_turns=3, max_seconds=seconds),
                   live=True, monitor=False, use_uia=False, foreground=lambda: winfocus.Foreground("Notes", "notes.exe"))
    t0 = time.perf_counter()
    run.start()
    await run.wait()
    clicks = [(e.x, e.y) for e in backend.posted if e.kind == "mouse_down" and e.x is not None]
    out = {"pin": pin, "seconds": round(time.perf_counter() - t0, 1), "turns": run.turns, "state": run.state, "error": run.error,
           "seconds_per_turn": round((time.perf_counter() - t0) / max(1, run.turns), 1), **judge(clicks[0] if clicks else None)}
    if run.error and not clicks:      # the made-up window never changes, so a "nothing changed" ending after a click is expected; judge the click itself
        out["verdict"] = "failed: " + run.error[:160]
    elif out["hit"]:
        out["verdict"] = "good" if out["seconds_per_turn"] <= 6 else "accurate but slow"
    else:
        out["verdict"] = f"not good enough: the click went {out['landed']}" + (f", {out['miss_px']} px from the centre of Save" if "miss_px" in out else "")
    return out
