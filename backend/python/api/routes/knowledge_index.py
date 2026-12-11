"""Local mail/Drive/Calendar index (B1): status, search, sync now, settings, exclusions, wipe. Local API only; the phone has /remote/v1/index."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from knowledge import service

router = APIRouter()


class SearchIn(BaseModel):
    query: str = ""
    person: str = ""
    days: float | None = None
    sources: list[str] | None = None
    limit: int = 8


class SettingsIn(BaseModel):
    enabled: bool | None = None
    retention_days: int | None = None
    backfill_days: int | None = None


class ExclusionIn(BaseModel):
    kind: str
    value: str


@router.get("/status")
async def status():
    return await asyncio.to_thread(service.status)


@router.post("/search")
async def search(body: SearchIn):
    if not service.enabled():
        raise HTTPException(409, "the local index is switched off")
    hits = await asyncio.to_thread(service.search, body.query, person=body.person, days=body.days, sources=body.sources, limit=max(1, min(body.limit, 25)))
    return {"fresh": service.freshness_text("gmail"), "results": [h.__dict__ for h in hits]}


@router.put("/settings")
async def settings(body: SettingsIn):
    return await asyncio.to_thread(service.configure, enabled=body.enabled, retention_days=body.retention_days, backfill_days=body.backfill_days)


@router.post("/sync")
async def sync_now():
    """Run one bounded sync pass now (the scheduler does this every 10 minutes while the index is switched on)."""
    return await service.sync_job(force=service.enabled())


@router.post("/exclusions")
async def add_exclusion(body: ExclusionIn):
    try:
        return await asyncio.to_thread(service.add_exclusion, body.kind, body.value)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/exclusions")
async def remove_exclusion(kind: str, value: str):
    return await asyncio.to_thread(service.remove_exclusion, kind, value)


@router.delete("")
async def wipe():
    """Delete the whole local copy (documents, text, vectors, sync progress). Gmail and Drive are untouched."""
    return await service.wipe()
