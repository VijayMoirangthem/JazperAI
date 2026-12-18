"""Jazper Hands (computer control), local API: settings, status, start, stop, live stream of the run, and the last screen picture for the approval card.

Phone: /remote/v1/hands (api/routes/remote.py). Rules and limits: hands/service.py.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response, StreamingResponse
from hands import service
from pydantic import BaseModel

router = APIRouter()


class SettingsIn(BaseModel):
    enabled: bool | None = None
    vision_model: str | None = None
    decider_model: str | None = None
    phone_start: bool | None = None
    daily_cap: int | None = None
    max_turns: int | None = None
    max_seconds: int | None = None
    max_actions: int | None = None
    never_titles: list[str] | None = None


class ConsentIn(BaseModel):
    provider: str
    allowed: bool = True


class StartIn(BaseModel):
    task: str


@router.get("/status")
async def status():
    return service.status()


@router.get("/runs")
async def runs(limit: int = 20):
    return {"runs": service.runs(limit)}


@router.get("/models")
async def models():
    """Models you could use to read the screen (providers with a key). 'may_read_images' is a guess from the name; Test proves it."""
    return {"models": await service.models()}


class TestIn(BaseModel):
    pin: str


@router.post("/test-model")
async def test_model(body: TestIn):
    """Try one model on a MADE-UP window (no input posted, none of your screen sent): can it read it, click where it means, how fast."""
    try:
        return await service.test_model(body.pin.strip())
    except service.HandsRefused as e:
        raise HTTPException(409, str(e)) from None


@router.put("/settings")
async def settings(body: SettingsIn):
    try:
        return service.configure(**body.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.put("/consent")
async def consent(body: ConsentIn):
    if not body.provider.strip():
        raise HTTPException(400, "which provider?")
    return service.consent(body.provider.strip(), body.allowed)


class NoteIn(BaseModel):
    app: str
    line: str = ""


@router.get("/app-notes")
async def list_app_notes():
    return {"notes": service.app_notes().all()}


@router.post("/app-notes")
async def add_app_note(body: NoteIn):
    from hands.app_notes import AppNotesError
    try:
        app, lines = service.app_notes().add(body.app, body.line)
    except AppNotesError as e:
        raise HTTPException(400, str(e)) from None
    return {"app": app, "lines": lines}


@router.delete("/app-notes")
async def remove_app_note(app: str):
    return {"removed": service.app_notes().remove(app)}


@router.post("/start")
async def start(body: StartIn):
    try:
        return await service.start(body.task, source="desktop")
    except service.HandsRefused as e:
        raise HTTPException(409, str(e)) from None


@router.post("/stop")
async def stop():
    return {"stopped": service.stop("stopped from the desktop app")}


@router.get("/frame")
async def frame():
    """The newest screen picture of the running task (JPEG), for the approval card. 404 when nothing is running; never stored."""
    run = service.current()
    jpg = run.thumbnail() if run else None
    if not jpg:
        raise HTTPException(404, "no picture")
    return Response(jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/events")
async def events():
    """Server-sent events: the run's snapshot whenever it changes (about twice a second at most), ends when the run ends."""
    async def gen():
        last = None
        for _ in range(3600):
            run = service.current()
            st = service.status()
            snap = run.snapshot() if run else (st["pending"] or {"state": "idle", **(st["last"] or {})})
            body = json.dumps(snap, default=str)
            if body != last:
                yield f"data: {body}\n\n"
                last = body
            if not run and not st["pending"]:
                return
            await asyncio.sleep(0.5)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})
