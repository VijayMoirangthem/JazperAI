"""`open "Name"` on Windows: a web link, a mail draft, a known folder, or an app the system can start by name.

Ours (Freefall's Windows client is a separate app). Everything goes through ShellExecute (os.startfile): no shell, no arguments, so a name can
never carry a command line. The safety gate has already judged the line (open_links rules, self-launch and terminal refusals) before it gets here.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

FOLDERS = {"downloads": "Downloads", "documents": "Documents", "desktop": "Desktop", "pictures": "Pictures", "music": "Music", "videos": "Videos"}
# Names people say mapped to what ShellExecute resolves through App Paths / PATH.
ALIASES = {
    "chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "microsoft edge": "msedge", "firefox": "firefox",
    "notepad": "notepad", "calculator": "calc", "calc": "calc", "paint": "mspaint", "word": "winword", "microsoft word": "winword",
    "excel": "excel", "microsoft excel": "excel", "powerpoint": "powerpnt", "outlook": "outlook", "file explorer": "explorer",
    "explorer": "explorer", "files": "explorer", "settings": "ms-settings:", "snipping tool": "snippingtool", "vscode": "code",
    "visual studio code": "code", "code": "code", "spotify": "spotify", "whatsapp": "whatsapp:", "photos": "ms-photos:", "calendar": "outlookcal:",
}
_SAFE_NAME = re.compile(r"^[\w .+()&'\-]{1,60}$")
_LINK = re.compile(r"^(https?://|mailto:)\S+$", re.I)


class OpenError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def resolve(name: str) -> tuple[str, str]:
    """(what to hand ShellExecute, the name to show). Raises OpenError."""
    name = (name or "").strip()
    if _LINK.match(name):
        return name, name.split("?", 1)[0][:80]
    low = name.lower().removesuffix(".exe")
    if low in FOLDERS:
        path = Path.home() / FOLDERS[low]
        if path.is_dir():
            return str(path), FOLDERS[low]
    if low in ALIASES:
        return ALIASES[low], name
    if not _SAFE_NAME.match(name) or any(c in name for c in "\\/:"):
        raise OpenError("open_not_found", f'"{name[:40]}" is not a name Hands can open; use the Start menu: press win, type the name')
    return name, name


def open_target(name: str) -> str:
    """Open it; returns the display name. Raises OpenError."""
    if sys.platform != "win32":
        raise OpenError("unsupported", "open works on Windows only")
    target, shown = resolve(name)
    try:
        os.startfile(target)  # noqa: S606 - ShellExecute of a vetted name or http(s)/mailto link; no arguments, no shell
    except OSError as e:
        raise OpenError("open_not_found", f'nothing named "{shown[:40]}" could be opened ({e.strerror or e})') from None
    return shown
