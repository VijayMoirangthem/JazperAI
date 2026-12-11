"""Import skills from a local SKILL.md tree (the Hermes set in Project_References/hermes-agent/skills).

Everything imported lands UNREVIEWED and DISABLED: unusable until the founder approves it (agents/skills.review). Local files only; no network.
Our own learned skills are never overwritten. See docs/openjarvis-adoption/C1-skills-standard-import.md and C2.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from agents import skill_scan
from agents.skill_format import SkillDoc, SkillFormatError, parse_skill_md
from memory.db import aio

MAX_FILES = 2000


@dataclass
class Candidate:
    path: str                       # relative to the source root, shown in reports
    doc: SkillDoc | None = None
    scan: skill_scan.Scan | None = None
    error: str | None = None
    action: str = ""                # new | update | unchanged | skip-own | skip-error

    def line(self) -> str:
        if self.error:
            return f"SKIP   {self.path}: {self.error}"
        d, s = self.doc, self.scan
        caps = ",".join(s.capabilities) or "-"
        flags = f"  FLAGS: {'; '.join(s.flags)}" if s.flags else ""
        return f"{self.action.upper():9}{d.name:34} risk={s.risk:6} caps={caps}{flags}"


def read_tree(root: Path) -> list[tuple[str, str]]:
    """(relative path, text) of every SKILL.md under root. Symlinks and files outside root are ignored."""
    root = Path(root).resolve()
    out: list[tuple[str, str]] = []
    for p in sorted(root.rglob("SKILL.md")):
        if len(out) >= MAX_FILES:
            break
        try:
            if p.is_symlink() or not p.resolve().is_relative_to(root):
                continue
            out.append((p.relative_to(root).as_posix(), p.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    return out


def build(files: list[tuple[str, str]], source: str) -> list[Candidate]:
    seen: set[str] = set()
    out: list[Candidate] = []
    for rel, text in files:
        c = Candidate(path=rel)
        try:
            c.doc = parse_skill_md(text, pointer=f"{source}/{rel}")
        except SkillFormatError as e:
            c.error, c.action = str(e), "skip-error"
            out.append(c)
            continue
        if c.doc.name in seen:
            c.error, c.action, c.doc = "duplicate name in this import", "skip-error", None
            out.append(c)
            continue
        seen.add(c.doc.name)
        c.scan = skill_scan.scan(c.doc.description + "\n" + text)       # scan the whole original, not only the stored part
        out.append(c)
    return out


async def classify(cands: list[Candidate]) -> None:
    """Decide new / update / unchanged / skip-own against what is stored. Needs the database."""
    for c in cands:
        if c.error:
            continue
        rows = await aio.fetch("SELECT trust_tier, content_hash FROM shared.skills WHERE name=$1", c.doc.name)
        if not rows:
            c.action = "new"
        elif rows[0]["trust_tier"] == "own":
            c.action = "skip-own"
        elif rows[0]["content_hash"] == c.doc.content_hash:
            c.action = "unchanged"
        else:
            c.action = "update"


async def apply(cands: list[Candidate], source: str, by: str = "import") -> dict:
    """Write new/updated candidates, unreviewed and disabled. Returns counts."""
    n = {"new": 0, "update": 0, "unchanged": 0, "skip-own": 0, "skip-error": 0}
    for c in cands:
        n[c.action] = n.get(c.action, 0) + 1
        if c.action not in ("new", "update"):
            continue
        d, s = c.doc, c.scan
        meta = json.dumps(s.public() | {"notes": d.notes, "tags": d.tags, "path": c.path})
        if c.action == "new":
            await aio.execute(
                "INSERT INTO shared.skills(name, description, body, created_by, enabled, source, trust_tier, capabilities, scan, content_hash) "
                "VALUES($1,$2,$3,$4,false,$5,'unreviewed',$6::jsonb,$7::jsonb,$8)",
                d.name, d.description, d.body, f"import:{source}", f"{source}/{c.path}", json.dumps(s.capabilities), meta, d.content_hash)
            v = 1
        else:
            await aio.execute(
                "UPDATE shared.skills SET description=$2, body=$3, version=version+1, updated_at=now(), enabled=false, trust_tier='unreviewed', "
                "capabilities=$4::jsonb, scan=$5::jsonb, content_hash=$6, reviewed_at=NULL, reviewed_by=NULL WHERE name=$1",
                d.name, d.description, d.body, json.dumps(s.capabilities), meta, d.content_hash)
            v = (await aio.fetch("SELECT version FROM shared.skills WHERE name=$1", d.name))[0]["version"]
        await aio.execute("INSERT INTO shared.skill_history(name, version, body, changed_by, reason) VALUES($1,$2,$3,$4,$5)", d.name, v, d.body, by, f"imported from {source}/{c.path}")
    try:
        from core import audit
        await audit.write("create_origins", "skills-imported", {"source": source, "counts": n, "by": by})
    except Exception:  # noqa: BLE001
        pass
    return n
