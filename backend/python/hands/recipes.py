"""Everyday PC tasks that need no model at all: open an app, open a site, search the web, play something on YouTube.

Ours. Each step becomes one `open` of an app name or an https link through the vetted opener (no typing, no clicking, no screen pictures), so it is
instant and works with any model setup. Steps it cannot do this way (log in, pay, fill a form) are returned as `unknown` so the caller can say so.
"""
from __future__ import annotations

import re
from urllib.parse import quote_plus

SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com", "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com", "bookmyshow": "https://in.bookmyshow.com", "book my show": "https://in.bookmyshow.com",
    "netflix": "https://www.netflix.com", "amazon": "https://www.amazon.in", "flipkart": "https://www.flipkart.com", "github": "https://github.com",
    "whatsapp web": "https://web.whatsapp.com", "linkedin": "https://www.linkedin.com", "twitter": "https://x.com", "x": "https://x.com",
    "instagram": "https://www.instagram.com", "facebook": "https://www.facebook.com", "wikipedia": "https://www.wikipedia.org",
    "drive": "https://drive.google.com", "google drive": "https://drive.google.com", "calendar": "https://calendar.google.com",
}
APPS = {"chrome", "google chrome", "edge", "microsoft edge", "firefox", "notepad", "calculator", "paint", "word", "excel", "powerpoint", "outlook",
        "file explorer", "explorer", "settings", "snipping tool", "vscode", "visual studio code", "spotify", "whatsapp", "photos", "calendar app"}
BROWSERS = {"chrome", "google chrome", "edge", "microsoft edge", "firefox", "browser", "the browser", "a browser"}
_SPLIT = re.compile(r"\s*(?:,|;|\band then\b|\bthen\b|\band\b|\bafter that\b)\s*", re.I)
_DOMAIN = re.compile(r"^(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})(/\S*)?$", re.I)
_SEARCH = re.compile(r"^(?:search|google|look up|find)(?:\s+for)?\s+(.+?)(?:\s+(?:on|in|using)\s+(?:the\s+)?(youtube|google|chrome|browser|edge|firefox|the web|web))?$", re.I)
_PLAY = re.compile(r"^play\s+(.+?)(?:\s+(?:on|in)\s+youtube)?$", re.I)
_OPEN = re.compile(r"^(?:open|launch|start|go to|visit|browse(?: to)?)\s+(?:the\s+|a\s+|my\s+)?(.+)$", re.I)


def plan(task: str) -> tuple[list[tuple[str, str]], list[str]]:
    """(steps, unknown): steps are ("open", app-or-link) in order; unknown are the parts that need a person or a vision model."""
    steps: list[tuple[str, str]] = []
    unknown: list[str] = []
    text = re.sub(r"^\s*(?:please\s+|can you\s+|could you\s+|jasper[, ]+|hey\s+)+", "", task.strip(), flags=re.I).rstrip(" .?!")
    # "search for a and b" must stay together: only split where the next piece starts with a verb we know
    pieces, cur = [], ""
    for part in re.split(r"(\s*(?:,|;|\band then\b|\bthen\b|\band\b|\bafter that\b)\s*)", text, flags=re.I):
        if _SPLIT.fullmatch(part or "") and part.strip():
            nxt_ok = True
            cur_s = cur
            pieces.append(cur_s) if cur_s.strip() else None
            cur = ""
            continue
        cur += part
    if cur.strip():
        pieces.append(cur)
    # re-join pieces that are not an action ("avengers" after "and") onto the previous one
    merged: list[str] = []
    for p in pieces:
        p = p.strip()
        if not p:
            continue
        if merged and not re.match(r"^(open|launch|start|go to|visit|browse|search|google|look up|find|play|book|watch|buy|order|log ?in|sign|pay|type|click|download|send)\b", p, re.I):
            merged[-1] += " and " + p
        else:
            merged.append(p)
    for p in merged:
        low = p.lower()
        m = _PLAY.match(p)
        if m:
            steps.append(("open", "https://www.youtube.com/results?search_query=" + quote_plus(m.group(1))))
            continue
        m = _SEARCH.match(p)
        if m:
            where = (m.group(2) or "google").lower()
            q = m.group(1).strip()
            base = "https://www.youtube.com/results?search_query=" if where == "youtube" else "https://www.google.com/search?q="
            steps.append(("open", base + quote_plus(q)))
            continue
        m = _OPEN.match(p)
        if m:
            name = m.group(1).strip().lower()
            if name in BROWSERS or name in APPS:
                steps.append(("open", "chrome" if name in ("browser", "the browser", "a browser") else name))
                continue
            if name in SITES:
                steps.append(("open", SITES[name]))
                continue
            d = _DOMAIN.match(name)
            if d:
                steps.append(("open", "https://" + d.group(1) + (d.group(2) or "")))
                continue
        if low in SITES:
            steps.append(("open", SITES[low]))
            continue
        unknown.append(p)
    # opening Chrome and then a link: the link already opens in the default browser, so a bare browser step before a link is redundant but harmless
    return steps, unknown
