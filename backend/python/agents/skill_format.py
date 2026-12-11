"""SKILL.md reader (the open agentskills.io layout used by the Hermes skills): frontmatter + markdown body.

Idea from OpenJarvis skills parser (strict pass, tolerant pass with field mapping). Hostile input is expected: every limit below
exists so a bad file is skipped with a reason, never raises, never executes anything. See docs/openjarvis-adoption/C1-skills-standard-import.md.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

import yaml

MAX_FILE = 200_000
MAX_FRONT = 20_000
DESC_MAX = 200
BODY_MAX = 6000
_NAME_STRICT = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class SkillFormatError(ValueError):
    """The file cannot be used; the message is the reason shown in the import report."""


@dataclass
class SkillDoc:
    name: str
    description: str
    body: str
    tags: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)       # unknown frontmatter, kept for display only, never executed
    notes: list[str] = field(default_factory=list)     # what the tolerant pass changed
    truncated: int = 0                                  # characters left out of the stored body
    content_hash: str = ""


def _clean(s: str) -> str:
    return _CTRL.sub("", s).replace("\r\n", "\n").replace("\r", "\n")


def _slug(name: str) -> str:
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", name.lower())).strip("-")[:60]


def _tags(front: dict) -> list[str]:
    cands = [front.get("tags")]
    meta = front.get("metadata")
    if isinstance(meta, dict):
        cands.append(meta.get("tags"))
        for v in meta.values():                          # vendor namespaces, e.g. metadata.hermes.tags
            if isinstance(v, dict):
                cands.append(v.get("tags"))
    out: list[str] = []
    for c in cands:
        if isinstance(c, list):
            out += [str(t).strip()[:30] for t in c if isinstance(t, (str, int)) and str(t).strip()]
    return list(dict.fromkeys(out))[:12]


def fit_body(body: str, pointer: str) -> tuple[str, int]:
    """Fit the body into BODY_MAX at a paragraph boundary, with an explicit note instead of a silent cut. Returns (text, chars_left_out)."""
    body = body.strip()
    if len(body) <= BODY_MAX:
        return body, 0
    note = f"\n\n[... shortened on import: {{n}} characters left out. Full text: {pointer}]"
    room = BODY_MAX - len(note.format(n=len(body)))
    cut = body[:room]
    para = cut.rfind("\n\n")
    if para > room * 0.5:
        cut = cut[:para]
    return cut.rstrip() + note.format(n=len(body) - len(cut)), len(body) - len(cut)


def parse_skill_md(text: str, pointer: str = "the original SKILL.md") -> SkillDoc:
    if not isinstance(text, str) or not text.strip():
        raise SkillFormatError("empty file")
    if len(text) > MAX_FILE:
        raise SkillFormatError(f"file too large ({len(text)} characters)")
    text = _clean(text.lstrip("﻿"))
    m = re.match(r"^---\n(.*?)\n---[ \t]*(?:\n|$)(.*)$", text, re.S)
    if not m:
        raise SkillFormatError("no frontmatter block (---) at the top")
    if len(m.group(1)) > MAX_FRONT:
        raise SkillFormatError("frontmatter too large")
    try:
        front = yaml.safe_load(m.group(1))
    except yaml.YAMLError:
        raise SkillFormatError("frontmatter is not valid YAML") from None
    if not isinstance(front, dict):
        raise SkillFormatError("frontmatter is not a mapping")
    raw_body = m.group(2)
    notes: list[str] = []

    raw_name = front.get("name")
    if not isinstance(raw_name, str) or not raw_name.strip():
        raise SkillFormatError("missing name")
    raw_name = raw_name.strip()
    if any(x in raw_name for x in ("/", "\\", "..", "\x00")):
        raise SkillFormatError("name contains path characters")
    name = raw_name
    if not _NAME_STRICT.match(name):
        name = _slug(raw_name)
        if not _NAME_STRICT.match(name):
            raise SkillFormatError(f"name '{raw_name[:40]}' cannot be made kebab-case")
        notes.append(f"name normalised to {name}")

    desc = front.get("description")
    if not isinstance(desc, str) or not desc.strip():
        first = next((p.strip() for p in raw_body.split("\n\n") if p.strip() and not p.strip().startswith("#")), "")
        if not first:
            raise SkillFormatError("missing description")
        desc = first
        notes.append("description taken from the first paragraph")
    desc = " ".join(desc.split())
    if len(desc) > DESC_MAX:
        desc = desc[:DESC_MAX - 1].rstrip() + "…"
        notes.append("description shortened")

    if not raw_body.strip():
        raise SkillFormatError("empty body")
    body, left_out = fit_body(raw_body, pointer)
    if left_out:
        notes.append(f"body shortened ({left_out} characters left out, pointer added)")
    known = {"name", "description", "tags"}
    meta = {k: v for k, v in front.items() if k not in known and isinstance(k, str)}
    digest = hashlib.sha256(f"{name}\n{desc}\n{raw_body.strip()}".encode()).hexdigest()
    return SkillDoc(name=name, description=desc, body=body, tags=_tags(front), metadata=_trim(meta), notes=notes, truncated=left_out, content_hash=digest)


def _trim(v, depth: int = 0):
    """Keep unknown frontmatter small and plain (it is only shown, never used)."""
    if depth > 3:
        return None
    if isinstance(v, dict):
        return {str(k)[:40]: _trim(x, depth + 1) for k, x in list(v.items())[:20]}
    if isinstance(v, list):
        return [_trim(x, depth + 1) for x in v[:20]]
    return v if isinstance(v, (int, float, bool)) or v is None else str(v)[:200]


def to_skill_md(name: str, description: str, body: str, version: int = 1) -> str:
    """Export one of our skills as a SKILL.md so it can be backed up or shared."""
    front = yaml.safe_dump({"name": name, "description": description, "version": f"{version}.0.0"}, sort_keys=False, allow_unicode=True).strip()
    return f"---\n{front}\n---\n\n{body.strip()}\n"
