"""Import SKILL.md skills from a local folder. Dry run by default.

  python scripts/skills_import.py --source Project_References/hermes-agent/skills            # report only
  python scripts/skills_import.py --source Project_References/hermes-agent/skills --apply    # write (unreviewed, disabled)
  python scripts/skills_import.py --list                                                      # what is waiting for review
  python scripts/skills_import.py --approve NAME [--ack]   |   --reject NAME
"""
import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "python"))


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--approve")
    ap.add_argument("--reject")
    ap.add_argument("--ack", action="store_true", help="accept dangerous capabilities when approving")
    a = ap.parse_args()
    from agents import skill_import, skills
    if a.list:
        for s in await skills.list_skills():
            if s.get("trust_tier", "own") != "own":
                print(f"{s['trust_tier']:16} {'on ' if s['enabled'] else 'off'} {s['name']:34} caps={s.get('capabilities')}")
        return 0
    if a.approve or a.reject:
        r = await skills.review(a.approve or a.reject, approve=bool(a.approve), by="founder", acknowledge_dangerous=a.ack)
        print(r)
        return 0 if r.get("ok") else 1
    if not a.source:
        ap.error("--source is required")
    src = Path(a.source)
    if not src.is_absolute():
        src = ROOT / src
    cands = skill_import.build(skill_import.read_tree(src), src.parent.name if src.name == "skills" else src.name)
    if not await skills._trust_ready():
        print("The trust columns are missing: run the database migrations (alembic upgrade head) first. Import stays off until then.")
        return 2
    await skill_import.classify(cands)
    for c in cands:
        print(c.line())
    print(f"\n{len(cands)} skill files found.")
    if a.apply:
        print(await skill_import.apply(cands, src.parent.name if src.name == "skills" else src.name))
    else:
        print("Dry run: nothing written. Add --apply to import (they stay unreviewed and disabled).")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
