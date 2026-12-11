"""Chat fast path: content questions about mail and Drive ("what did Kunal say about the offer letter", "which doc mentions the budget") are answered
from the local index in milliseconds, written deterministically (the model never invents results). Anything about *live state* (latest, unread, today)
is NOT handled here and keeps going to Gmail. Returns None whenever the index cannot answer, so today's behaviour is the fallback."""
from __future__ import annotations

import re
from datetime import datetime
from typing import AsyncIterator

from core.language import detect
from knowledge import search as ks
from knowledge import service

Event = dict
_MAIL = re.compile(r"\b(e-?mails?|mails?|inbox|gmail|messages?)\b|ईमेल|मेल", re.I)
_DOC = re.compile(r"\b(docs?|documents?|files?|drive|sheets?|spreadsheets?|slides?|notes?)\b|फाइल|फ़ाइल|दस्तावेज", re.I)
_CONTENT = re.compile(r"\b(about|regarding|mention(?:s|ed|ing)?|says?|said|wrote|written|discuss(?:es|ed)?|containing|contains|talk(?:s|ed)? about|baare mein|bare mein|ke baare|ke bare|kya kaha|kya likha|kya bola|bola tha|likha tha|batao.*baare)\b|के बारे में|क्या कहा|क्या लिखा", re.I)
_LIVE = re.compile(r"\b(latest|unread|today|aaj|new|newest|recent|naye|naya|abhi|just now|last hour|yesterday|kal)\b|आज|ताज़ा|नए|नया", re.I)
_ACT = re.compile(r"\b(send|write to|draft|compose|reply|respond|forward|delete|trash|archive|unsubscribe|share|create|move|rename|edit|bhejo|bhej|likho|hatao|delete karo)\b|भेज|हटा", re.I)
_WHO = re.compile(r"\b(?:what did|what has|kya)\s+([A-Za-z][\w.\-]*)\s+(?:say|said|write|wrote|ne|kaha|likha|bola)\b|\b(?:from|by)\s+([A-Za-z][\w.\-]*)\b|\b([A-Za-z][\w.\-]*)\s+(?:ka|ki|ke|ne)\s+(?!baare|bare)(?:\w+\s+){0,2}(?:mail|email|doc|file)", re.I)
_NOISE = frozenset("""what did does do say said wrote write written about regarding mention mentions mentioned any the a an my me i you is are was were of to in on for and or
from by with email emails mail mails inbox gmail message messages doc docs document documents file files drive sheet sheets slide slides note notes find search show tell give list
which who where when that this it kya ne ka ki ke se mein me baare bare bola kaha likha tha hai hain koi mera meri mere dikhao batao do please pls plz jazper bhai yaar""".split())
_T = {
    "english": {"hdr": "From your local mail/Drive index ({fresh}), {n} match(es):", "more": "Say 'full email from {who}' to read one completely."},
    "hinglish": {"hdr": "Aapke local mail/Drive index se ({fresh}), {n} match mile:", "more": "Poora email padhne ke liye bolo 'full email from {who}'."},
    "hindi": {"hdr": "आपके लोकल मेल/ड्राइव इंडेक्स से ({fresh}), {n} मिलान:", "more": "पूरा ईमेल पढ़ने के लिए कहें 'full email from {who}'।"},
}


def parse(text: str) -> tuple[str, str, list[str]] | None:
    """(topic words, person, sources) for a content question, else None."""
    t = text or ""
    if _LIVE.search(t) or _ACT.search(t):
        return None
    mail, doc = bool(_MAIL.search(t)), bool(_DOC.search(t))
    who = ""
    m = _WHO.search(t)
    if m:
        who = next((g for g in m.groups() if g), "")
    if who.lower() in _NOISE:
        who = ""
    named_person_says = bool(re.search(r"\b(what did|kya)\s+\w+\s+(say|said|write|wrote|ne)\b", t, re.I))
    if not (mail or doc or named_person_says) or not _CONTENT.search(t):
        return None
    words = [w for w in ks.terms(t) if w not in _NOISE and w != who.lower()]
    if not words:
        return None
    sources = ["gmail"] if mail and not doc else ["drive"] if doc and not mail else None
    return " ".join(words), who, sources or ["gmail", "drive"]


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d %b %Y") if ts else ""


async def _answer(text: str, topic: str, who: str, sources: list[str], hits) -> AsyncIterator[Event]:
    tr = _T[detect(text)]
    yield {"tool": {"name": "knowledge", "label": "Searching your local index", "status": "ok", "result": f"{len(hits)} match(es)"}}
    lines = [tr["hdr"].format(fresh=service.freshness_text("gmail"), n=len(hits)), ""]
    for i, h in enumerate(hits, 1):
        sender = re.sub(r"<[^>]+>", "", h.author).strip().strip('"') or "?"
        who_part = f"{sender} - " if h.source == "gmail" else ""
        lines.append(f"{i}. {who_part}{re.sub(chr(10), ' ', h.title)[:90]} ({_when(h.ts)})" + (f"  {h.url}" if h.source != "gmail" and h.url else ""))
        snip = re.sub(r"\s+", " ", h.snippet).strip()
        if snip and not snip.startswith("(same"):
            lines.append(f"   {snip[:150]}")
    if who and "gmail" in sources:
        lines += ["", tr["more"].format(who=who)]
    yield {"delta": "\n".join(lines)}


def match(text: str):
    """Factory for the fast path, or None (index off / stale / empty / no hits / not a content question)."""
    p = parse(text)
    if p is None:
        return None
    topic, who, sources = p
    if not service.usable("gmail" if "gmail" in sources else sources[0]):
        return None
    hits = service.search(topic, person=who, sources=sources, limit=6)
    if not hits:
        return None     # not in the index: let the live path / model try
    return lambda: _answer(text, topic, who, sources, hits)
