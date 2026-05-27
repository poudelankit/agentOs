"""Projects API — CRUD + member management."""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import ProjectPermission, get_current_user
from app.database import get_db
from app.models.audit_log import AuditLog
from app.models.project import Project
from app.models.project_member import ProjectMember
from app.models.user import User

router = APIRouter(prefix="/api/projects", tags=["projects"])


# ── Schemas ─────────────────────────────────────────────────────────────────

class ProjectCreateRequest(BaseModel):
    name: str
    description: str | None = None
    goal: str | None = None
    final_decider_type: str = "human"
    decision_policy: dict = {}
    review_policy: dict = {}
    cost_policy: dict = {}


class ProjectUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    goal: str | None = None
    status: str | None = None
    final_decider_type: str | None = None
    decision_policy: dict | None = None
    review_policy: dict | None = None
    cost_policy: dict | None = None


class ProjectResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    goal: str | None
    status: str
    final_decider_type: str
    decision_policy: dict
    review_policy: dict
    cost_policy: dict
    owner_user_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class InviteMemberRequest(BaseModel):
    email: str
    role: str = "editor"
    permissions: list[str] = []


class MemberResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str | None
    role: str
    permissions: list
    status: str

    class Config:
        from_attributes = True


# ── Routes ───────────────────────────────────────────────────────────────────

@router.post("", response_model=ProjectResponse, status_code=201)
async def create_project(
    body: ProjectCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    project = Project(
        name=body.name,
        description=body.description,
        goal=body.goal,
        final_decider_type=body.final_decider_type,
        decision_policy=body.decision_policy,
        review_policy=body.review_policy,
        cost_policy=body.cost_policy,
        owner_user_id=current_user.id,
        final_decider_user_id=current_user.id,
    )
    db.add(project)
    await db.flush()

    # Add creator as owner
    member = ProjectMember(
        project_id=project.id,
        user_id=current_user.id,
        role="owner",
        permissions=[],
    )
    db.add(member)

    # Audit
    db.add(AuditLog(
        project_id=project.id, actor_type="human_user",
        actor_id=str(current_user.id), action="project.created",
        resource_type="project", resource_id=str(project.id),
    ))
    return project


@router.get("", response_model=list[ProjectResponse])
async def list_projects(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.is_superuser:
        result = await db.execute(select(Project).order_by(Project.created_at.desc()))
    else:
        result = await db.execute(
            select(Project)
            .join(ProjectMember, ProjectMember.project_id == Project.id)
            .where(
                ProjectMember.user_id == current_user.id,
                ProjectMember.status == "active",
            )
            .order_by(Project.created_at.desc())
        )
    return list(result.scalars().all())


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: uuid.UUID,
    _: ProjectMember = Depends(ProjectPermission("project.read")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: uuid.UUID,
    body: ProjectUpdateRequest,
    membership: ProjectMember = Depends(ProjectPermission("project.update")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    for field, val in body.model_dump(exclude_none=True).items():
        setattr(project, field, val)
    return project


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project_id: uuid.UUID,
    membership: ProjectMember = Depends(ProjectPermission("project.delete")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    await db.delete(project)


# ── Members ──────────────────────────────────────────────────────────────────

@router.get("/{project_id}/members", response_model=list[MemberResponse])
async def list_members(
    project_id: uuid.UUID,
    _: ProjectMember = Depends(ProjectPermission("project.read")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ProjectMember, User)
        .join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project_id)
    )
    rows = result.all()
    return [
        MemberResponse(
            user_id=m.user_id,
            email=u.email,
            display_name=u.display_name,
            role=m.role,
            permissions=m.permissions,
            status=m.status,
        )
        for m, u in rows
    ]


@router.post("/{project_id}/members/invite", response_model=MemberResponse, status_code=201)
async def invite_member(
    project_id: uuid.UUID,
    body: InviteMemberRequest,
    membership: ProjectMember = Depends(ProjectPermission("member.invite")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.email == body.email))
    target = result.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    existing = await db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == target.id,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="User is already a member")

    new_member = ProjectMember(
        project_id=project_id,
        user_id=target.id,
        role=body.role,
        permissions=body.permissions,
        invited_by_user_id=membership.user_id,
    )
    db.add(new_member)

    return MemberResponse(
        user_id=target.id,
        email=target.email,
        display_name=target.display_name,
        role=new_member.role,
        permissions=new_member.permissions,
        status=new_member.status,
    )
