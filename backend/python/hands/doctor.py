"""`python -m hands.doctor`: what Jazper Hands can see on this PC. Captures ONE frame locally and sends nothing anywhere; posts no input."""
from __future__ import annotations

import sys
import time


def main() -> int:
    from hands import winfocus
    from hands._win32 import ensure_dpi_aware
    from hands.capture.backends import make_backend
    from hands.capture.displays import list_displays
    from hands.capture.gate import encode_jpeg

    ok = True
    ensure_dpi_aware()
    displays = list_displays()
    print(f"displays: {len(displays)}")
    for d in displays:
        print(f"  #{d.display_id} {int(d.width_pt)}x{int(d.height_pt)} at ({int(d.x)},{int(d.y)}) scale {d.scale} {'main' if d.is_main else ''}")
    if not displays:
        print("FAIL: no display found")
        return 1
    be = make_backend("auto")
    t0 = time.perf_counter()
    img = be.grab(displays[0], 1280)
    ms = (time.perf_counter() - t0) * 1000
    jpg = encode_jpeg(img, 70)
    print(f"capture ({be.name}): {img.width}x{img.height} in {ms:.0f} ms, jpeg {len(jpg) // 1024} KB (kept in memory only, not saved)")
    fg = winfocus.foreground()
    print(f"foreground: process={fg.process or '?'} title_chars={len(fg.title)} blocked={winfocus.blocked_reason(fg) or 'no'}")
    from hands.act.interrupt import UserInputMonitor
    from hands.safety.killswitch import KillSwitch
    m = UserInputMonitor(KillSwitch())
    m.start() if hasattr(m, "start") else None
    time.sleep(0.3)
    print(f"input hook: {'ERROR ' + m.error if m.error else 'ok'}")
    ok = ok and not m.error
    if hasattr(m, "stop"):
        m.stop()
    print("READY" if ok else "NOT READY")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
