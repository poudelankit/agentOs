"""
Tasks API — task detail, reassign, rerun, and output management.
"""
from datetime import datetime
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.auth.dependencies import get_current_user, ProjectPermission
from app.models.user import User
from app.models.task import Task
from app.models.agent_output import AgentOutput
from app.models.run import Run
from app.telemetry.logger import get_logger

router = APIRouter(prefix="/api", tags=["tasks"])
log = get_logger("tasks")


class TaskRead(BaseModel):
    id: str
    run_id: str
    title: str
    objective: str
    assigned_agent_id: Optional[str]
    status: str
    priority: str
    sequence_order: int
    constraints: list
    acceptance_criteria: list
    expires_at: Optional[datetime]
    timeout_action: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class AgentOutputRead(BaseModel):
    id: str
    task_id: str
    agent_id: Optional[str]
    output: dict
    confidence: Optional[float]
    status: str
    deviation_flags: list
    agent_version: Optional[int]
    model_name_used: Optional[str]
    context_pack_hash: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class TaskReassign(BaseModel):
    agent_id: str


class TaskUpdate(BaseModel):
    priority: Optional[str] = Field(None, pattern=r"^(low|medium|high|critical)$")
    title: Optional[str] = None
    objective: Optional[str] = None
    timeout_action: Optional[str] = None


async def _get_task_with_project(
    task_id: str, db: AsyncSession
) -> tuple[Task, str]:
    """Get task and its project_id (via run)."""
    task = await db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    run = await db.get(Run, task.run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Parent run not found")
    return task, run.project_id


@router.get("/tasks/{task_id}", response_model=TaskRead)
async def get_task(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get task details."""
    task, project_id = await _get_task_with_project(task_id, db)
    checker = ProjectPermission("project.read")
    await checker(project_id=project_id, current_user=current_user, db=db)
    return task


@router.patch("/tasks/{task_id}", response_model=TaskRead)
async def update_task(
    task_id: str,
    body: TaskUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update task metadata (editors and above)."""
    task, project_id = await _get_task_with_project(task_id, db)
    checker = ProjectPermission("run.create")
    await checker(project_id=project_id, current_user=current_user, db=db)

    for field, value in body.model_dump(exclude_none=True).items():
        setattr(task, field, value)

    await db.commit()
    await db.refresh(task)
    return task


@router.post("/tasks/{task_id}/reassign", response_model=TaskRead)
async def reassign_task(
    task_id: str,
    body: TaskReassign,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Reassign a task to a different agent (admin+ only)."""
    task, project_id = await _get_task_with_project(task_id, db)
    checker = ProjectPermission("task.reassign")
    await checker(project_id=project_id, current_user=current_user, db=db)

    if task.status not in ("pending", "assigned", "needs_revision"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot reassign task with status '{task.status}'"
        )

    old_agent = task.assigned_agent_id
    task.assigned_agent_id = body.agent_id
    task.status = "assigned"

    await db.commit()
    await db.refresh(task)

    log.info("task_reassigned", task_id=task_id, from_agent=old_agent,
             to_agent=body.agent_id, by_user=current_user.id)
    return task


@router.post("/tasks/{task_id}/rerun", response_model=TaskRead)
async def rerun_task(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Reset a failed/rejected task to pending for re-execution (admin+ only)."""
    task, project_id = await _get_task_with_project(task_id, db)
    checker = ProjectPermission("task.reassign")
    await checker(project_id=project_id, current_user=current_user, db=db)

    if task.status not in ("failed", "rejected", "needs_revision"):
        raise HTTPException(
            status_code=400,
            detail=f"Can only rerun failed/rejected tasks, got status '{task.status}'"
        )

    # Supersede existing outputs
    result = await db.execute(
        select(AgentOutput).where(
            AgentOutput.task_id == task_id,
            AgentOutput.status.in_(["draft", "approved"])
        )
    )
    for output in result.scalars().all():
        output.status = "superseded"

    task.status = "pending"
    await db.commit()
    await db.refresh(task)

    log.info("task_rerun", task_id=task_id, requested_by=current_user.id)
    return task


@router.get("/tasks/{task_id}/outputs", response_model=list[AgentOutputRead])
async def list_task_outputs(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all agent outputs for a task (newest first)."""
    task, project_id = await _get_task_with_project(task_id, db)
    checker = ProjectPermission("project.read")
    await checker(project_id=project_id, current_user=current_user, db=db)

    result = await db.execute(
        select(AgentOutput)
        .where(AgentOutput.task_id == task_id)
        .order_by(AgentOutput.created_at.desc())
    )
    return result.scalars().all()


@router.get("/tasks/{task_id}/outputs/latest", response_model=AgentOutputRead)
async def get_latest_output(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get the most recent non-superseded output for a task."""
    task, project_id = await _get_task_with_project(task_id, db)
    checker = ProjectPermission("project.read")
    await checker(project_id=project_id, current_user=current_user, db=db)

    result = await db.execute(
        select(AgentOutput)
        .where(AgentOutput.task_id == task_id, AgentOutput.status != "superseded")
        .order_by(AgentOutput.created_at.desc())
        .limit(1)
    )
    output = result.scalar_one_or_none()
    if not output:
        raise HTTPException(status_code=404, detail="No output found for this task")
    return output
