"""Runs API — create, control, stream, and query runs."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import AsyncGenerator

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import ProjectPermission, get_current_user
from app.database import get_db, AsyncSessionLocal
from app.events import run_event_store, sse_manager
from app.models.hitl_request import HitlRequest
from app.models.interrupt import Interrupt
from app.models.project_member import ProjectMember
from app.models.run import Run
from app.models.task import Task
from app.models.upload import Upload
from app.models.user import User
from app.config import settings

router = APIRouter(tags=["runs"])


# ── Schemas ─────────────────────────────────────────────────────────────────

class AttachmentRef(BaseModel):
    """Lightweight reference to an already-uploaded file."""
    upload_id: str
    filename: str
    content_type: str
    category: str        # image | document | text
    storage_path: str


class RunCreateRequest(BaseModel):
    user_request: str
    attachments: list[AttachmentRef] = []


class InterruptRequest(BaseModel):
    message: str
    interrupt_type: str = "new_context"
    priority: str = "medium"
    requires_replan: bool = False


class RunResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    user_request: str
    attachments: list[dict] = []
    status: str
    current_phase: str | None
    created_at: datetime
    completed_at: datetime | None

    class Config:
        from_attributes = True


class TaskResponse(BaseModel):
    id: uuid.UUID
    title: str
    objective: str
    status: str
    priority: str
    assigned_agent_id: uuid.UUID | None
    expires_at: datetime | None
    created_at: datetime

    class Config:
        from_attributes = True


# ── Routes ───────────────────────────────────────────────────────────────────

@router.post("/api/projects/{project_id}/runs", response_model=RunResponse, status_code=201)
async def create_run(
    project_id: uuid.UUID,
    body: RunCreateRequest,
    background_tasks: BackgroundTasks,
    membership: ProjectMember = Depends(ProjectPermission("run.create")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Validate and resolve attachment references
    attachment_data: list[dict] = []
    for att_ref in body.attachments:
        result = await db.execute(
            select(Upload).where(
                Upload.id == uuid.UUID(att_ref.upload_id),
                Upload.project_id == project_id,
                Upload.is_active.is_(True),
            )
        )
        upload = result.scalar_one_or_none()
        if not upload:
            raise HTTPException(
                status_code=404,
                detail=f"Upload {att_ref.upload_id} not found in this project.",
            )
        attachment_data.append({
            "upload_id": str(upload.id),
            "filename": upload.original_filename,
            "content_type": upload.content_type,
            "category": att_ref.category,
            "storage_path": upload.storage_path,
        })

    run = Run(
        project_id=project_id,
        created_by_user_id=current_user.id,
        user_request=body.user_request,
        attachments=attachment_data,
        status="created",
    )
    db.add(run)
    await db.flush()

    await run_event_store.append_event(
        db=db,
        project_id=project_id,
        run_id=run.id,
        event_type="run.created",
        actor_type="human_user",
        actor_id=str(current_user.id),
        payload={
            "user_request": body.user_request,
            "attachment_count": len(attachment_data),
        },
    )

    # Enqueue the run for async execution
    background_tasks.add_task(_enqueue_run, str(run.id))
    return run


@router.get("/api/projects/{project_id}/runs", response_model=list[RunResponse])
async def list_runs(
    project_id: uuid.UUID,
    _: ProjectMember = Depends(ProjectPermission("project.read")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Run).where(Run.project_id == project_id).order_by(Run.created_at.desc()).limit(100)
    )
    return list(result.scalars().all())


@router.get("/api/runs/{run_id}", response_model=RunResponse)
async def get_run(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Run).where(Run.id == run_id))
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@router.post("/api/runs/{run_id}/pause", response_model=RunResponse)
async def pause_run(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    run = await _get_run_or_404(run_id, db)
    if run.status not in ("agent_execution", "review", "planning"):
        raise HTTPException(status_code=400, detail=f"Cannot pause run in status '{run.status}'")
    run.status = "paused_by_human"
    await run_event_store.append_event(
        db=db, project_id=run.project_id, run_id=run.id,
        event_type="run.paused", actor_type="human_user", actor_id=str(current_user.id),
    )
    return run


@router.post("/api/runs/{run_id}/resume", response_model=RunResponse)
async def resume_run(
    run_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    run = await _get_run_or_404(run_id, db)
    if run.status != "paused_by_human":
        raise HTTPException(status_code=400, detail="Run is not paused")
    run.status = "agent_execution"
    await run_event_store.append_event(
        db=db, project_id=run.project_id, run_id=run.id,
        event_type="run.resumed", actor_type="human_user", actor_id=str(current_user.id),
    )
    background_tasks.add_task(_enqueue_run, str(run.id))
    return run


@router.post("/api/runs/{run_id}/cancel", response_model=RunResponse)
async def cancel_run(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    run = await _get_run_or_404(run_id, db)
    if run.status in ("completed", "cancelled", "failed"):
        raise HTTPException(status_code=400, detail="Run is already finished")
    run.status = "cancelled"
    run.completed_at = datetime.now(timezone.utc)
    await run_event_store.append_event(
        db=db, project_id=run.project_id, run_id=run.id,
        event_type="run.cancelled", actor_type="human_user", actor_id=str(current_user.id),
    )
    await sse_manager.close_run_stream(str(run.id))
    return run


@router.post("/api/runs/{run_id}/interrupt", status_code=201)
async def interrupt_run(
    run_id: uuid.UUID,
    body: InterruptRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    run = await _get_run_or_404(run_id, db)
    if run.status in ("completed", "cancelled", "failed"):
        raise HTTPException(status_code=400, detail="Cannot interrupt a finished run")

    interrupt = Interrupt(
        project_id=run.project_id,
        run_id=run.id,
        submitted_by_user_id=current_user.id,
        interrupt_type=body.interrupt_type,
        message=body.message,
        priority=body.priority,
        requires_replan=body.requires_replan,
        status="pending",
        expires_at=datetime.now(timezone.utc) + timedelta(
            minutes=settings.DEFAULT_HITL_TIMEOUT_MINUTES
        ),
        timeout_action="pause_run",
    )
    db.add(interrupt)
    await db.flush()

    await run_event_store.append_event(
        db=db, project_id=run.project_id, run_id=run.id,
        event_type="human_interrupt.received",
        actor_type="human_user", actor_id=str(current_user.id),
        payload={"interrupt_id": str(interrupt.id), "message": body.message},
    )
    await sse_manager.broadcast(
        str(run.id), "human_interrupt.received",
        {"interrupt_id": str(interrupt.id), "message": body.message},
    )
    return {"interrupt_id": str(interrupt.id), "status": "pending"}


# ── Streaming ────────────────────────────────────────────────────────────────

@router.get("/api/runs/{run_id}/stream")
async def stream_run_events(
    run_id: uuid.UUID,
    after_sequence: int = Query(default=0),
    db: AsyncSession = Depends(get_db),
):
    """SSE endpoint — sends live run events. Replays missed events first."""
    result = await db.execute(select(Run).where(Run.id == run_id))
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    # Replay missed events
    missed = await run_event_store.get_events(db=db, run_id=run_id, after_sequence=after_sequence)

    async def event_generator() -> AsyncGenerator[str, None]:
        import json
        for ev in missed:
            yield f"event: {ev.event_type}\ndata: {json.dumps({'sequence': ev.sequence, 'payload': ev.payload})}\nid: {ev.sequence}\n\n"
        async for data in sse_manager.subscribe(str(run_id)):
            yield data

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/api/runs/{run_id}/events")
async def get_run_events(
    run_id: uuid.UUID,
    after_sequence: int = Query(default=0),
    limit: int = Query(default=200, le=500),
    db: AsyncSession = Depends(get_db),
):
    events = await run_event_store.get_events(
        db=db, run_id=run_id, after_sequence=after_sequence, limit=limit
    )
    return [
        {
            "id": str(e.id),
            "sequence": e.sequence,
            "event_type": e.event_type,
            "actor_type": e.actor_type,
            "actor_id": e.actor_id,
            "payload": e.payload,
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]


@router.get("/api/runs/{run_id}/tasks", response_model=list[TaskResponse])
async def list_run_tasks(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Task).where(Task.run_id == run_id).order_by(Task.sequence_order)
    )
    return list(result.scalars().all())


# ── Helpers ──────────────────────────────────────────────────────────────────

async def _get_run_or_404(run_id: uuid.UUID, db: AsyncSession) -> Run:
    result = await db.execute(select(Run).where(Run.id == run_id))
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


def _enqueue_run(run_id: str) -> None:
    """Enqueue run execution to Celery worker."""
    try:
        from app.workers.run_worker import execute_run
        execute_run.delay(run_id)
    except Exception as exc:
        import logging
        logging.getLogger(__name__).error("Failed to enqueue run %s: %s", run_id, exc)
