"""What is in front on Windows, and the sensitive-window block list (decision F-D10).

Ours (not from Freefall). The block list is deliberately blunt: if the foreground window looks like a password manager, a bank or payment page,
a sign-in prompt, or Jazper's own approval screens, no frame is sent to the model and no input is posted until it is gone.
"""
from __future__ import annotations

import ctypes
import os
import re
import sys
from dataclasses import dataclass
from ctypes import wintypes

# Process names (without .exe) that are always blocked.
BLOCKED_PROCESSES = frozenset({
    "1password", "bitwarden", "keepass", "keepassxc", "lastpass", "dashlane", "nordpass", "roboform", "enpass",
    "credentialuibroker", "consent", "lockapp", "logonui", "securityhealthsystray", "windowsdefender",
})
# Title fragments (case-insensitive) that block: banking, payments, sign-in, secrets, our own approvals.
BLOCKED_TITLE = re.compile(
    r"(password|passkey|sign in|sign-in|log in|login|two-factor|verification code|2fa|one-time|authenticator|"
    r"bank|banking|netbanking|paypal|stripe|payment|checkout|credit card|upi|wallet|"
    r"private key|secret|api key|token|recovery key|bitlocker|windows security|user account control|"
    r"jazper.*(approv|pair|vault)|(approv|vault).*jazper)", re.I)


@dataclass(frozen=True)
class Foreground:
    title: str = ""
    process: str = ""
    pid: int = 0
    hwnd: int = 0


def blocked_reason(fg: Foreground, extra_titles: tuple[str, ...] = (), extra_processes: tuple[str, ...] = ()) -> str | None:
    """Why this window must not be shown to a model or typed into, or None."""
    proc = (fg.process or "").lower().removesuffix(".exe")
    if proc in BLOCKED_PROCESSES or proc in {p.lower() for p in extra_processes}:
        return f"{proc} is on the never-capture list"
    title = fg.title or ""
    if BLOCKED_TITLE.search(title):
        return "the window title looks like a sign-in, payment, secret or approval screen"
    if any(t and t.lower() in title.lower() for t in extra_titles):
        return "the window title is on your never-capture list"
    return None


def foreground() -> Foreground:
    """The window in front now; an empty Foreground if it cannot be read (callers treat unknown as 'ask')."""
    if sys.platform != "win32":
        return Foreground()
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return Foreground()
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        name = ""
        h = kernel32.OpenProcess(0x1000, False, pid.value)       # PROCESS_QUERY_LIMITED_INFORMATION
        if h:
            try:
                size = wintypes.DWORD(520)
                path = ctypes.create_unicode_buffer(520)
                if kernel32.QueryFullProcessImageNameW(h, 0, path, ctypes.byref(size)):
                    name = os.path.basename(path.value)
            finally:
                kernel32.CloseHandle(h)
        return Foreground(title=buf.value, process=name, pid=int(pid.value), hwnd=int(hwnd or 0))
    except Exception:  # noqa: BLE001
        return Foreground()
