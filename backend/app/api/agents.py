"""Agents API — CRUD, prompt versioning, test execution."""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import ProjectPermission, get_current_user
from app.database import get_db
from app.models.agent import Agent
from app.models.agent_prompt_version import AgentPromptVersion
from app.models.audit_log import AuditLog
from app.models.project_member import ProjectMember
from app.models.user import User

router = APIRouter(tags=["agents"])


# ── Schemas ─────────────────────────────────────────────────────────────────

class AgentCreateRequest(BaseModel):
    name: str
    role: str
    authority_level: str = "worker"  # worker | reviewer | super
    model_id: uuid.UUID
    system_prompt: str = ""
    tools_allowed: list[str] = []
    memory_access_level: str = "project_relevant"
    output_schema: dict | None = None
    can_make_final_decision: bool = False


class AgentUpdateRequest(BaseModel):
    name: str | None = None
    role: str | None = None
    authority_level: str | None = None
    model_id: uuid.UUID | None = None
    system_prompt: str | None = None
    tools_allowed: list[str] | None = None
    memory_access_level: str | None = None
    output_schema: dict | None = None
    can_make_final_decision: bool | None = None
    change_reason: str | None = None


class AgentResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    role: str
    authority_level: str
    model_id: uuid.UUID
    system_prompt: str
    tools_allowed: list
    memory_access_level: str
    can_make_final_decision: bool
    is_active: bool
    version: int
    created_at: datetime

    class Config:
        from_attributes = True


class PromptVersionResponse(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    version: int
    role: str
    system_prompt: str
    tools_allowed: list
    prompt_hash: str
    change_reason: str | None
    created_at: datetime

    class Config:
        from_attributes = True


# ── Routes ───────────────────────────────────────────────────────────────────

@router.post("/api/projects/{project_id}/agents", response_model=AgentResponse, status_code=201)
async def create_agent(
    project_id: uuid.UUID,
    body: AgentCreateRequest,
    membership: ProjectMember = Depends(ProjectPermission("agent.create")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    prompt_hash = hashlib.sha256(body.system_prompt.encode()).hexdigest()
    agent = Agent(
        project_id=project_id,
        name=body.name,
        role=body.role,
        authority_level=body.authority_level,
        model_id=body.model_id,
        system_prompt=body.system_prompt,
        tools_allowed=body.tools_allowed,
        memory_access_level=body.memory_access_level,
        output_schema=body.output_schema,
        can_make_final_decision=body.can_make_final_decision,
        prompt_hash=prompt_hash,
        version=1,
    )
    db.add(agent)
    await db.flush()

    # Create initial prompt version
    pv = AgentPromptVersion(
        agent_id=agent.id,
        version=1,
        role=body.role,
        system_prompt=body.system_prompt,
        tools_allowed=body.tools_allowed,
        memory_access_level=body.memory_access_level,
        output_schema=body.output_schema,
        prompt_hash=prompt_hash,
        changed_by_user_id=current_user.id,
        change_reason="Initial version",
    )
    db.add(pv)
    await db.flush()

    agent.current_prompt_version_id = pv.id

    db.add(AuditLog(
        project_id=project_id, actor_type="human_user",
        actor_id=str(current_user.id), action="agent.created",
        resource_type="agent", resource_id=str(agent.id),
    ))
    return agent


@router.get("/api/projects/{project_id}/agents", response_model=list[AgentResponse])
async def list_agents(
    project_id: uuid.UUID,
    _: ProjectMember = Depends(ProjectPermission("project.read")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Agent).where(Agent.project_id == project_id, Agent.is_active.is_(True))
        .order_by(Agent.created_at)
    )
    return list(result.scalars().all())


@router.get("/api/agents/{agent_id}", response_model=AgentResponse)
async def get_agent(agent_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


@router.patch("/api/agents/{agent_id}", response_model=AgentResponse)
async def update_agent(
    agent_id: uuid.UUID,
    body: AgentUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Track prompt changes
    prompt_changed = body.system_prompt and body.system_prompt != agent.system_prompt
    role_changed = body.role and body.role != agent.role

    for field, val in body.model_dump(exclude_none=True, exclude={"change_reason"}).items():
        setattr(agent, field, val)

    if prompt_changed or role_changed:
        new_version = agent.version + 1
        new_hash = hashlib.sha256((body.system_prompt or agent.system_prompt).encode()).hexdigest()
        pv = AgentPromptVersion(
            agent_id=agent.id,
            version=new_version,
            role=body.role or agent.role,
            system_prompt=body.system_prompt or agent.system_prompt,
            tools_allowed=body.tools_allowed or agent.tools_allowed,
            memory_access_level=body.memory_access_level or agent.memory_access_level,
            output_schema=body.output_schema or agent.output_schema,
            prompt_hash=new_hash,
            changed_by_user_id=current_user.id,
            change_reason=body.change_reason,
        )
        db.add(pv)
        await db.flush()
        agent.version = new_version
        agent.current_prompt_version_id = pv.id
        agent.prompt_hash = new_hash

    db.add(AuditLog(
        project_id=agent.project_id, actor_type="human_user",
        actor_id=str(current_user.id), action="agent.updated",
        resource_type="agent", resource_id=str(agent.id),
    ))
    return agent


@router.get("/api/agents/{agent_id}/prompt-versions", response_model=list[PromptVersionResponse])
async def list_prompt_versions(agent_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AgentPromptVersion)
        .where(AgentPromptVersion.agent_id == agent_id)
        .order_by(AgentPromptVersion.version.desc())
    )
    return list(result.scalars().all())


@router.delete("/api/agents/{agent_id}", status_code=204)
async def delete_agent(
    agent_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Soft-delete: mark inactive so FK references in runs/tasks remain valid
    agent.is_active = False
    db.add(AuditLog(
        project_id=agent.project_id, actor_type="human_user",
        actor_id=str(current_user.id), action="agent.deleted",
        resource_type="agent", resource_id=str(agent.id),
    ))
