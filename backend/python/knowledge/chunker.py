"""Turn raw text into clean, searchable chunks. Pure functions."""
from __future__ import annotations

import re

CHUNK = 800
OVERLAP = 100
_QUOTE_HDR = re.compile(r"^\s*(On .{5,120} wrote:|-{2,}\s*Original Message\s*-{2,}|From:\s.+\bSent:\s|Le .{5,120} a écrit\s*:|.{0,80} ने लिखा:)\s*$", re.I)
_SIG_START = re.compile(r"^(--\s*$|_{5,}\s*$|Sent from my .+|Get Outlook for .+|Regards,?\s*$|Best regards,?\s*$|Thanks and regards,?\s*$|Warm regards,?\s*$|Sincerely,?\s*$)", re.I)
_FOOTER = re.compile(r"(unsubscribe|view (this email )?in (your )?browser|you are receiving this)", re.I)
_KEY_PATTERNS = [
    re.compile(r"\b(?:sk|gsk|pk|rk)[-_][A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=\-]{20,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),  # JWT
    re.compile(r"\b[A-Fa-f0-9]{40,}\b"),
    re.compile(r"\b[A-Za-z0-9+/_\-]{48,}={0,2}\b"),
]


_LABELLED = re.compile(r"(?i)\b(password|passwd|pwd|passcode|otp|pin|api[_ -]?key|secret|token)(\s*(?:is|:|=)\s*)\S{4,}")


def redact(text: str) -> str:
    """Key-like strings never reach the index."""
    text = _LABELLED.sub(lambda m: f"{m.group(1)}{m.group(2)}[redacted]", text)
    for rx in _KEY_PATTERNS:
        text = rx.sub("[redacted]", text)
    return text


def clean_email_body(body: str, limit: int = 20_000) -> str:
    """Drop quoted replies, signatures and footers; keep the new text."""
    lines = body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    for ln in lines:
        s = ln.strip()
        if _QUOTE_HDR.match(ln) or (s.startswith("On ") and s.endswith("wrote:")):
            break
        if _SIG_START.match(s) and len(out) >= 1:
            break
        if s.startswith(">"):
            continue
        out.append(ln)
    text = "\n".join(out)
    kept = [p for p in re.split(r"\n{2,}", text) if not (_FOOTER.search(p) and len(p) < 400)]
    text = "\n\n".join(kept)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:limit]


def chunk_text(text: str, size: int = CHUNK, overlap: int = OVERLAP) -> list[str]:
    """Paragraph-aware chunks of about `size` characters with a little overlap so a phrase split at a boundary is still findable."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    paras = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    pieces: list[str] = []
    for p in paras:  # a single huge paragraph is cut on sentence/space boundaries
        while len(p) > size:
            cut = max(p.rfind(". ", 0, size), p.rfind("\n", 0, size), p.rfind("। ", 0, size), p.rfind(" ", 0, size))
            cut = cut + 1 if cut > size // 3 else size
            pieces.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            pieces.append(p)
    chunks, cur = [], ""
    for piece in pieces:
        if cur and len(cur) + len(piece) + 2 > size:
            chunks.append(cur)
            tail = cur[-overlap:] if overlap else ""
            cur = (tail + "\n" + piece) if tail else piece
        else:
            cur = (cur + "\n\n" + piece) if cur else piece
    if cur:
        chunks.append(cur)
    return chunks
