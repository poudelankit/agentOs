"""Runs API — create, control, stream, and query runs."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import AsyncGenerator

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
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
    error_message: str | None = None
    final_output: dict | None = None
    retry_count: int = 0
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


class TaskOutputResponse(BaseModel):
    task_id: uuid.UUID
    task_title: str
    task_objective: str
    task_status: str
    task_sequence_order: int
    output_id: uuid.UUID | None = None
    output: dict | None = None
    confidence: float | None = None
    output_status: str | None = None
    deviation_flags: list = []
    model_name_used: str | None = None
    output_created_at: datetime | None = None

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


MAX_RUN_RETRIES = 3


@router.post("/api/runs/{run_id}/retry", response_model=RunResponse)
async def retry_run(
    run_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    run = await _get_run_or_404(run_id, db)
    if run.status != "failed":
        raise HTTPException(status_code=400, detail="Only failed runs can be retried")
    if run.retry_count >= MAX_RUN_RETRIES:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum of {MAX_RUN_RETRIES} retries reached for this run",
        )

    # Reset failed/running tasks back to assigned so the worker re-executes them
    tasks_result = await db.execute(
        select(Task).where(
            Task.run_id == run_id,
            Task.status.in_(["rejected", "running", "failed"]),
        )
    )
    for task in tasks_result.scalars().all():
        task.status = "assigned"
        task.completed_at = None

    run.status = "created"
    run.retry_count = (run.retry_count or 0) + 1
    run.error_message = None
    run.completed_at = None
    run.current_phase = None

    await run_event_store.append_event(
        db=db,
        project_id=run.project_id,
        run_id=run.id,
        event_type="run.retry_scheduled",
        actor_type="human_user",
        actor_id=str(current_user.id),
        payload={
            "retry_count": run.retry_count,
            "message": f"Run retry #{run.retry_count} scheduled",
        },
    )
    await db.commit()
    background_tasks.add_task(_enqueue_run, str(run.id))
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
    """
    SSE endpoint — replays missed DB events then streams live events via Redis.

    Wire format: every message is a plain `data: {json}\n\n` line (no named
    `event:` prefix).  The JSON matches the RunEvent schema so the frontend
    can dispatch by event_type inside the payload.
    """
    import json as _json

    result = await db.execute(select(Run).where(Run.id == run_id))
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    # Fetch missed events before the SSE subscription opens
    missed = await run_event_store.get_events(db=db, run_id=run_id, after_sequence=after_sequence)

    async def event_generator() -> AsyncGenerator[str, None]:
        # 1. Replay committed historical events from DB
        for ev in missed:
            evt_dict = {
                "id": str(ev.id),
                "sequence": ev.sequence,
                "event_type": ev.event_type,
                "actor_type": ev.actor_type,
                "actor_id": ev.actor_id,
                "payload": ev.payload,
                "created_at": ev.created_at.isoformat() if ev.created_at else None,
            }
            yield f"data: {_json.dumps(evt_dict)}\n\n"

        # 2. If run is already terminal, no need to subscribe
        if run.status in ("completed", "failed", "cancelled"):
            return

        # 3. Subscribe to Redis for live events
        async for chunk in sse_manager.subscribe(str(run_id)):
            yield chunk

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


@router.get("/api/runs/{run_id}/outputs", response_model=list[TaskOutputResponse])
async def list_run_outputs(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Return each task's latest non-superseded output for a run."""
    from app.models.agent_output import AgentOutput

    tasks_result = await db.execute(
        select(Task).where(Task.run_id == run_id).order_by(Task.sequence_order)
    )
    tasks = tasks_result.scalars().all()

    rows: list[TaskOutputResponse] = []
    for task in tasks:
        output_result = await db.execute(
            select(AgentOutput)
            .where(AgentOutput.task_id == task.id, AgentOutput.status != "superseded")
            .order_by(AgentOutput.created_at.desc())
            .limit(1)
        )
        output = output_result.scalar_one_or_none()
        rows.append(
            TaskOutputResponse(
                task_id=task.id,
                task_title=task.title,
                task_objective=task.objective,
                task_status=task.status,
                task_sequence_order=task.sequence_order,
                output_id=output.id if output else None,
                output=output.output if output else None,
                confidence=(
                    float(output.confidence)
                    if output and output.confidence is not None
                    else None
                ),
                output_status=output.status if output else None,
                deviation_flags=output.deviation_flags if output else [],
                model_name_used=output.model_name_used if output else None,
                output_created_at=output.created_at if output else None,
            )
        )
    return rows


# ── Artifact endpoints ───────────────────────────────────────────────────────

class ArtifactResponse(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    task_id: uuid.UUID | None
    agent_id: uuid.UUID | None
    filename: str
    content_type: str
    size_bytes: int
    description: str | None
    created_at: datetime

    class Config:
        from_attributes = True


@router.get("/api/runs/{run_id}/artifacts", response_model=list[ArtifactResponse])
async def list_run_artifacts(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """List all files produced by agents during this run."""
    from app.models.run_artifact import RunArtifact
    result = await db.execute(
        select(RunArtifact).where(RunArtifact.run_id == run_id).order_by(RunArtifact.created_at)
    )
    return list(result.scalars().all())


@router.get("/api/runs/{run_id}/artifacts/zip")
async def download_artifacts_zip(
    run_id: uuid.UUID,
    token: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Download all run artifacts as a single ZIP file."""
    import io
    import zipfile
    from pathlib import Path
    from app.config import settings
    from app.models.run_artifact import RunArtifact

    result = await db.execute(
        select(RunArtifact).where(RunArtifact.run_id == run_id).order_by(RunArtifact.created_at)
    )
    artifacts = result.scalars().all()

    if not artifacts:
        raise HTTPException(status_code=404, detail="No artifacts found for this run")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for art in artifacts:
            file_path = Path(settings.STORAGE_LOCAL_PATH) / art.storage_path
            if file_path.exists():
                zf.write(file_path, arcname=art.filename)

    buf.seek(0)
    zip_bytes = buf.read()
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="run-{str(run_id)[:8]}-files.zip"',
            "Content-Length": str(len(zip_bytes)),
        },
    )


@router.get("/api/artifacts/{artifact_id}/content")
async def get_artifact_content(
    artifact_id: uuid.UUID,
    token: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Serve a single artifact file for download / inline viewing."""
    from pathlib import Path
    from fastapi.responses import FileResponse
    from app.config import settings
    from app.models.run_artifact import RunArtifact

    result = await db.execute(select(RunArtifact).where(RunArtifact.id == artifact_id))
    artifact = result.scalar_one_or_none()
    if not artifact:
        raise HTTPException(status_code=404, detail="Artifact not found")

    file_path = Path(settings.STORAGE_LOCAL_PATH) / artifact.storage_path
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")

    return FileResponse(
        path=str(file_path),
        media_type=artifact.content_type,
        headers={"Content-Disposition": f'inline; filename="{artifact.filename}"'},
    )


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
