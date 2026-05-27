"""
FastAPI auth dependencies.
"""
from __future__ import annotations

import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import decode_token
from app.database import get_db
from app.models.project_member import ProjectMember
from app.models.project import Project
from app.models.user import User

bearer_scheme = HTTPBearer()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    token = credentials.credentials
    try:
        token_data = decode_token(token)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    result = await db.execute(select(User).where(User.id == uuid.UUID(token_data.sub)))
    user = result.scalar_one_or_none()
    if user is None or user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )
    return user


async def get_current_superuser(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_superuser:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Superuser required")
    return current_user


class ProjectPermission:
    """
    Dependency factory for project-level permission checks.

    Usage:
        @router.get("/projects/{project_id}/agents")
        async def list_agents(
            project_id: uuid.UUID,
            membership: ProjectMember = Depends(ProjectPermission("project.read")),
        ):
    """

    def __init__(self, required_permission: str):
        self.required_permission = required_permission

    async def __call__(
        self,
        project_id: uuid.UUID,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> ProjectMember:
        if current_user.is_superuser:
            # Superusers bypass project membership check
            result = await db.execute(
                select(ProjectMember).where(
                    ProjectMember.project_id == project_id,
                    ProjectMember.user_id == current_user.id,
                )
            )
            membership = result.scalar_one_or_none()
            if membership is None:
                # Return synthetic owner membership for superusers
                return ProjectMember(
                    project_id=project_id,
                    user_id=current_user.id,
                    role="owner",
                    permissions=["*"],
                )
            return membership

        result = await db.execute(
            select(ProjectMember).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == current_user.id,
                ProjectMember.status == "active",
            )
        )
        membership = result.scalar_one_or_none()

        if membership is None:
            # Distinguish "project deleted" from "not a member" — check existence
            proj_exists = await db.execute(
                select(Project.id).where(Project.id == project_id)
            )
            if proj_exists.scalar_one_or_none() is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Project not found",
                )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not a member of this project",
            )

        if not _has_permission(membership, self.required_permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission '{self.required_permission}' required",
            )
        return membership


# Role-based default permission sets
ROLE_PERMISSIONS: dict[str, list[str]] = {
    "owner": ["*"],
    "admin": [
        "project.read", "project.update",
        "member.invite", "member.remove",
        "provider.manage", "agent.create", "agent.update", "agent.prompt.update",
        "run.create", "run.pause", "run.resume", "run.cancel", "run.interrupt",
        "task.reassign", "review.create",
        "decision.approve", "decision.override",
        "memory.promote", "webhook.manage", "audit.read",
    ],
    "editor": [
        "project.read", "run.create", "run.pause", "run.resume", "run.interrupt",
        "task.reassign", "review.create", "agent.create", "agent.update",
    ],
    "reviewer": [
        "project.read", "review.create", "decision.approve",
    ],
    "viewer": ["project.read"],
}


def _has_permission(membership: ProjectMember, permission: str) -> bool:
    perms = membership.permissions or []
    role_perms = ROLE_PERMISSIONS.get(membership.role, [])
    all_perms = list(set(perms) | set(role_perms))
    return "*" in all_perms or permission in all_perms
