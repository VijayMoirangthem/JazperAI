"""Which element has keyboard focus, on Windows (UI Automation). Ours: Freefall's Windows app does this in its own client.

The safety gate asks about every typed space or Return unless it knows the focus is an ordinary text field: without this reader almost every
`type "hello world"` becomes a confirmation card. A small thread reads the focused element about 8 times a second and keeps the newest answer;
the loop only trusts an answer that is newer than the last line that moved focus (HandsBrain.client_focus).

The reader never raises: a missing comtypes, a hung app or a protected window just means "unknown", and unknown means the gate asks.
"""
from __future__ import annotations

import sys
import threading
import time

# UIA control type ids -> the role words the gate knows (hands/safety/gate.py TEXT_INPUT_ROLES / "field", "combobox", "document").
ROLES = {50000: "button", 50003: "combobox", 50004: "field", 50030: "document", 50011: "menu item", 50007: "list item", 50002: "check box",
         50013: "radio button", 50005: "link", 50018: "tab item", 50031: "split button", 50025: "custom"}
EDIT, DOCUMENT = 50004, 50030


def describe(control_type: int, name: str, password: bool) -> dict | None:
    """The element dict the gate reads, from the three UIA properties. A password box is a role the gate never types spaces into."""
    role = "password field" if password else ROLES.get(control_type)
    if not role:
        return None
    el = {"role": role}
    name = " ".join((name or "").split())[:120]
    if name:
        el["title"] = name
    return el


class FocusReader:
    """Newest known focused element, read on its own thread (COM must be initialised on the thread that uses it)."""

    def __init__(self, interval: float = 0.12):
        self.interval = interval
        self.element: dict | None = None
        self.read_at = 0.0           # time.monotonic() when `element` was read
        self.error: str | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> FocusReader:
        if sys.platform != "win32":
            self.error = "UI Automation is Windows-only"
            return self
        self._thread = threading.Thread(target=self._run, name="hands-uia", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def newest(self, after: float = 0.0) -> dict | None:
        """The focused element, only if it was read after monotonic time `after`."""
        return dict(self.element) if self.element is not None and self.read_at >= after else None

    def _run(self) -> None:
        try:
            import comtypes.client
            comtypes.CoInitialize()
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as ui
            auto = comtypes.CoCreateInstance(ui.CUIAutomation._reg_clsid_, interface=ui.IUIAutomation, clsctx=comtypes.CLSCTX_INPROC_SERVER)
        except Exception as e:  # noqa: BLE001 - no reader: the gate keeps asking
            self.error = f"{type(e).__name__}: {e}"[:200]
            return
        while not self._stop.is_set():
            try:
                el = auto.GetFocusedElement()
                self.element = describe(int(el.CurrentControlType), el.CurrentName or "", bool(el.CurrentIsPassword))
                self.read_at = time.monotonic()
            except Exception:  # noqa: BLE001 - focus in a protected or closing window: unknown for now
                self.element, self.read_at = None, time.monotonic()
            self._stop.wait(self.interval)
        try:
            comtypes.CoUninitialize()
        except Exception:  # noqa: BLE001
            pass
