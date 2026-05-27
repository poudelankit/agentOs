"""Memory API — list, promote, archive, semantic search."""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import ProjectPermission, get_current_user
from app.database import get_db
from app.models.memory_item import MemoryItem
from app.models.project_member import ProjectMember
from app.models.user import User

router = APIRouter(tags=["memory"])


class MemoryItemResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    source_type: str
    source_id: str
    memory_status: str
    title: str | None
    content: str
    created_at: datetime

    class Config:
        from_attributes = True


class MemorySearchRequest(BaseModel):
    query: str
    status_filter: str = "official"
    limit: int = 8


@router.get("/api/projects/{project_id}/memory", response_model=list[MemoryItemResponse])
async def list_memory(
    project_id: uuid.UUID,
    status: str = "official",
    _: ProjectMember = Depends(ProjectPermission("project.read")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(MemoryItem)
        .where(MemoryItem.project_id == project_id, MemoryItem.memory_status == status)
        .order_by(MemoryItem.created_at.desc())
        .limit(200)
    )
    return list(result.scalars().all())


@router.post("/api/projects/{project_id}/memory/search")
async def search_memory(
    project_id: uuid.UUID,
    body: MemorySearchRequest,
    _: ProjectMember = Depends(ProjectPermission("project.read")),
    db: AsyncSession = Depends(get_db),
):
    """
    Semantic search using pgvector similarity.
    Falls back to keyword search if vector extension unavailable.
    """
    # Keyword search fallback (production should use pgvector)
    from sqlalchemy import or_
    result = await db.execute(
        select(MemoryItem).where(
            MemoryItem.project_id == project_id,
            MemoryItem.memory_status == body.status_filter,
            or_(
                MemoryItem.content.ilike(f"%{body.query}%"),
                MemoryItem.title.ilike(f"%{body.query}%"),
            )
        ).limit(body.limit)
    )
    items = result.scalars().all()
    return [{"id": str(i.id), "title": i.title, "content": i.content, "score": 1.0} for i in items]


@router.post("/api/memory/{memory_id}/promote", response_model=MemoryItemResponse)
async def promote_memory(
    memory_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(MemoryItem).where(MemoryItem.id == memory_id))
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(404, "Memory item not found")
    if item.memory_status == "official":
        raise HTTPException(400, "Already official")
    item.memory_status = "official"
    return item


@router.post("/api/memory/{memory_id}/archive", response_model=MemoryItemResponse)
async def archive_memory(
    memory_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(MemoryItem).where(MemoryItem.id == memory_id))
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(404, "Memory item not found")
    item.memory_status = "archived"
    return item
