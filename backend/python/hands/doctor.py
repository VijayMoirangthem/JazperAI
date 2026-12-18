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
    from hands import selftest, service
    sys_ok = selftest.ok()
    print(f"python {sys.version.split()[0]}: safety-gate regex self-test {'ok' if sys_ok else 'FAILED'}")
    if not sys_ok:
        print("  " + selftest.explain().replace("\n", "\n  "))
        print("  Hands will refuse to run on this Python. Use Python 3.12 or newer for the backend.")
    ok = ok and sys_ok
    st = service.status()
    print(f"settings: enabled={st['settings']['enabled']} model={st['settings']['vision_model'] or '(none)'} consent={st['settings']['consented'] or '(none)'} ready_to_start={st['ready_to_start']}")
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
