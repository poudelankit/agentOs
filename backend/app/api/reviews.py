"""
Reviews API — submit, list, and query reviews for agent outputs.
"""
from datetime import datetime, timezone
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.auth.dependencies import get_current_user, ProjectPermission
from app.models.user import User
from app.models.review import Review
from app.models.agent_output import AgentOutput
from app.models.task import Task
from app.models.run import Run
from app.telemetry.logger import get_logger

router = APIRouter(prefix="/api", tags=["reviews"])
log = get_logger("reviews")


class ReviewCreate(BaseModel):
    output_id: str
    verdict: str = Field(..., pattern=r"^(approved|needs_revision|rejected)$")
    score: Optional[float] = Field(None, ge=0.0, le=1.0)
    issues: list[str] = []
    required_changes: list[dict] = []
    notes: Optional[str] = None


class ReviewRead(BaseModel):
    id: str
    output_id: str
    reviewer_agent_id: Optional[str]
    reviewer_user_id: Optional[str]
    review_type: str
    verdict: str
    score: Optional[float]
    issues: list
    required_changes: list
    notes: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


@router.post("/reviews", response_model=ReviewRead, status_code=status.HTTP_201_CREATED)
async def create_review(
    body: ReviewCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Submit a human review verdict for an agent output."""
    # Validate output exists and get project context
    output = await db.get(AgentOutput, body.output_id)
    if not output:
        raise HTTPException(status_code=404, detail="Agent output not found")

    # Get project_id via task → run
    task = await db.get(Task, output.task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    run = await db.get(Run, task.run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    # Require reviewer or editor+ role
    checker = ProjectPermission("review.create")
    await checker(project_id=run.project_id, current_user=current_user, db=db)

    review = Review(
        id=str(uuid.uuid4()),
        output_id=body.output_id,
        reviewer_user_id=current_user.id,
        review_type="human",
        verdict=body.verdict,
        score=body.score,
        issues=body.issues,
        required_changes=body.required_changes,
        notes=body.notes,
    )
    db.add(review)

    # Update output status based on verdict
    if body.verdict == "approved":
        output.status = "approved"
    elif body.verdict == "rejected":
        output.status = "rejected"
    elif body.verdict == "needs_revision":
        output.status = "draft"  # Reset for rework

    await db.commit()
    await db.refresh(review)

    log.info("review_created", review_id=review.id, verdict=body.verdict,
             reviewer=current_user.id, output_id=body.output_id)
    return review


@router.get("/outputs/{output_id}/reviews", response_model=list[ReviewRead])
async def list_reviews(
    output_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all reviews for a specific agent output."""
    result = await db.execute(
        select(Review)
        .where(Review.output_id == output_id)
        .order_by(Review.created_at.desc())
    )
    return result.scalars().all()


@router.get("/runs/{run_id}/reviews", response_model=list[ReviewRead])
async def list_run_reviews(
    run_id: str,
    verdict: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all reviews for all outputs in a run."""
    run = await db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    # Get all outputs for this run via tasks
    tasks_result = await db.execute(
        select(Task.id).where(Task.run_id == run_id)
    )
    task_ids = [row[0] for row in tasks_result]
    if not task_ids:
        return []

    outputs_result = await db.execute(
        select(AgentOutput.id).where(AgentOutput.task_id.in_(task_ids))
    )
    output_ids = [row[0] for row in outputs_result]
    if not output_ids:
        return []

    q = select(Review).where(Review.output_id.in_(output_ids))
    if verdict:
        q = q.where(Review.verdict == verdict)
    q = q.order_by(Review.created_at.desc())

    result = await db.execute(q)
    return result.scalars().all()
