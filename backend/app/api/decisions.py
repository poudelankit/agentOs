"""Decisions API — approve, override, list project truth."""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import ProjectPermission, get_current_user
from app.database import get_db
from app.models.audit_log import AuditLog
from app.models.decision import Decision
from app.models.memory_item import MemoryItem
from app.models.project_member import ProjectMember
from app.models.user import User

router = APIRouter(tags=["decisions"])


class DecisionCreateRequest(BaseModel):
    project_id: uuid.UUID
    run_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    output_id: uuid.UUID | None = None
    decision: str
    reason: str | None = None
    changes_to_official_memory: list[str] = []


class DecisionResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    task_id: uuid.UUID | None
    decider_type: str
    decider_id: str
    decision: str
    reason: str | None
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


@router.post("/api/decisions", response_model=DecisionResponse, status_code=201)
async def create_decision(
    body: DecisionCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    d = Decision(
        project_id=body.project_id,
        run_id=body.run_id,
        task_id=body.task_id,
        output_id=body.output_id,
        decider_type="human",
        decider_id=str(current_user.id),
        decision=body.decision,
        reason=body.reason,
        status="approved",
        changes_to_official_memory=body.changes_to_official_memory,
    )
    db.add(d)
    await db.flush()

    # Commit memory items
    if body.changes_to_official_memory:
        for key in body.changes_to_official_memory:
            mem = MemoryItem(
                project_id=body.project_id,
                source_type="decision",
                source_id=str(d.id),
                memory_status="official",
                title=key,
                content=body.decision,
            )
            db.add(mem)

    db.add(AuditLog(
        project_id=body.project_id, actor_type="human_user",
        actor_id=str(current_user.id), action="decision.approved",
        resource_type="decision", resource_id=str(d.id),
    ))
    return d


@router.get("/api/projects/{project_id}/decisions", response_model=list[DecisionResponse])
async def list_decisions(
    project_id: uuid.UUID,
    _: ProjectMember = Depends(ProjectPermission("project.read")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Decision)
        .where(Decision.project_id == project_id, Decision.status == "approved")
        .order_by(Decision.created_at.desc())
    )
    return list(result.scalars().all())


@router.post("/api/decisions/{decision_id}/override", response_model=DecisionResponse)
async def override_decision(
    decision_id: uuid.UUID,
    body: DecisionCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Decision).where(Decision.id == decision_id))
    old = result.scalar_one_or_none()
    if not old:
        raise HTTPException(404, "Decision not found")

    old.status = "overridden"

    new_d = Decision(
        project_id=old.project_id,
        run_id=old.run_id,
        task_id=old.task_id,
        output_id=old.output_id,
        decider_type="human",
        decider_id=str(current_user.id),
        decision=body.decision,
        reason=body.reason,
        status="approved",
        override_of_decision_id=old.id,
    )
    db.add(new_d)

    db.add(AuditLog(
        project_id=old.project_id, actor_type="human_user",
        actor_id=str(current_user.id), action="decision.overridden",
        resource_type="decision", resource_id=str(new_d.id),
    ))
    return new_d
