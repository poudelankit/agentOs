"""
Uploads API — multimodal file attachments for runs.
Files are stored on the local filesystem under STORAGE_LOCAL_PATH.
Supported: images (jpg/png/gif/webp), text/code files, PDFs.
"""
from __future__ import annotations

import mimetypes
import os
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import ProjectPermission, get_current_user
from app.auth.jwt import decode_token
from app.config import settings
from app.database import get_db
from app.models.project_member import ProjectMember
from app.models.upload import Upload
from app.models.user import User

router = APIRouter(tags=["uploads"])


async def _get_file_user(
    request: Request,
    token: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Auth dependency that accepts token from either:
    - Authorization: Bearer <token>  (standard API calls)
    - ?token=<token>  (browser <img src> / direct URL access)
    """
    auth_header = request.headers.get("Authorization", "")
    jwt = (
        auth_header.removeprefix("Bearer ").strip()
        if auth_header.startswith("Bearer ")
        else token
    )
    if not jwt:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        token_data = decode_token(jwt)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    result = await db.execute(select(User).where(User.id == uuid.UUID(token_data.sub)))
    user = result.scalar_one_or_none()
    if user is None or user.status != "active":
        raise HTTPException(status_code=401, detail="User not found or inactive")
    return user

# 20 MB per file
MAX_FILE_SIZE = 20 * 1024 * 1024

# Allowed MIME types grouped by category
ALLOWED_TYPES: dict[str, str] = {
    # Images
    "image/jpeg": "image",
    "image/jpg": "image",
    "image/png": "image",
    "image/gif": "image",
    "image/webp": "image",
    # Documents
    "application/pdf": "document",
    # Plain text / code
    "text/plain": "text",
    "text/markdown": "text",
    "text/x-python": "text",
    "text/x-script.python": "text",
    "application/json": "text",
    "text/javascript": "text",
    "application/javascript": "text",
    "text/typescript": "text",
    "text/html": "text",
    "text/css": "text",
    "text/csv": "text",
    "text/xml": "text",
    "application/xml": "text",
    "application/x-yaml": "text",
    "text/yaml": "text",
    "application/x-sh": "text",
    "text/x-shellscript": "text",
    "application/x-sql": "text",
    "text/x-sql": "text",
}

# Extensions that browsers/OS often report as octet-stream — map them to correct MIME
EXT_OVERRIDES: dict[str, str] = {
    ".py": "text/x-python",
    ".ts": "text/typescript",
    ".tsx": "text/typescript",
    ".jsx": "text/javascript",
    ".md": "text/markdown",
    ".yaml": "application/x-yaml",
    ".yml": "application/x-yaml",
    ".sh": "application/x-sh",
    ".sql": "text/x-sql",
    ".csv": "text/csv",
    ".json": "application/json",
    ".xml": "text/xml",
}


class UploadResponse(BaseModel):
    id: str
    filename: str
    content_type: str
    category: str           # image | document | text
    size_bytes: int
    created_at: datetime

    class Config:
        from_attributes = True


def _resolve_content_type(upload: UploadFile) -> str:
    """Fix content_type when browser sends application/octet-stream for code files."""
    ct = upload.content_type or "application/octet-stream"
    if ct in ("application/octet-stream", "text/plain"):
        ext = Path(upload.filename or "").suffix.lower()
        ct = EXT_OVERRIDES.get(ext, ct)
    return ct


def _storage_dir(project_id: str, upload_id: str) -> Path:
    base = Path(settings.STORAGE_LOCAL_PATH)
    d = base / "uploads" / project_id / upload_id
    d.mkdir(parents=True, exist_ok=True)
    return d


@router.post(
    "/api/projects/{project_id}/uploads",
    response_model=list[UploadResponse],
    status_code=201,
)
async def upload_files(
    project_id: uuid.UUID,
    files: list[UploadFile] = File(...),
    membership: ProjectMember = Depends(ProjectPermission("run.create")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload one or more files to attach to a run. Returns metadata for each."""
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")
    if len(files) > 10:
        raise HTTPException(status_code=400, detail="Maximum 10 files per upload batch")

    results: list[Upload] = []

    for upload_file in files:
        content_type = _resolve_content_type(upload_file)

        if content_type not in ALLOWED_TYPES:
            ext = Path(upload_file.filename or "").suffix.lower()
            raise HTTPException(
                status_code=415,
                detail=(
                    f"Unsupported file type '{content_type}' for '{upload_file.filename}'. "
                    f"Supported: images (jpg/png/gif/webp), PDF, and text/code files."
                ),
            )

        data = await upload_file.read()
        if len(data) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail=f"File '{upload_file.filename}' exceeds the 20 MB limit.",
            )

        upload_id = str(uuid.uuid4())
        storage_dir = _storage_dir(str(project_id), upload_id)
        safe_filename = Path(upload_file.filename or "file").name  # strip any path traversal
        dest = storage_dir / safe_filename
        dest.write_bytes(data)

        record = Upload(
            id=uuid.UUID(upload_id),
            project_id=project_id,
            uploaded_by_user_id=current_user.id,
            original_filename=safe_filename,
            content_type=content_type,
            size_bytes=len(data),
            storage_path=str(dest),
        )
        db.add(record)
        results.append(record)

    await db.flush()

    return [
        UploadResponse(
            id=str(r.id),
            filename=r.original_filename,
            content_type=r.content_type,
            category=ALLOWED_TYPES[r.content_type],
            size_bytes=r.size_bytes,
            created_at=r.created_at,
        )
        for r in results
    ]


@router.get("/api/uploads/{upload_id}/content")
async def serve_upload(
    upload_id: uuid.UUID,
    current_user: User = Depends(_get_file_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Serve the raw file bytes (for previewing images / documents in the UI).
    Accepts auth via Bearer header or ?token= query param (for <img src> use).
    """
    result = await db.execute(
        select(Upload).where(Upload.id == upload_id, Upload.is_active.is_(True))
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="Upload not found")
    if not os.path.exists(record.storage_path):
        raise HTTPException(status_code=404, detail="File not found on disk")
    return FileResponse(
        record.storage_path,
        media_type=record.content_type,
        filename=record.original_filename,
    )


@router.get(
    "/api/projects/{project_id}/uploads",
    response_model=list[UploadResponse],
)
async def list_uploads(
    project_id: uuid.UUID,
    _: ProjectMember = Depends(ProjectPermission("project.read")),
    db: AsyncSession = Depends(get_db),
):
    """List all active uploads for a project."""
    result = await db.execute(
        select(Upload)
        .where(Upload.project_id == project_id, Upload.is_active.is_(True))
        .order_by(Upload.created_at.desc())
    )
    records = result.scalars().all()
    return [
        UploadResponse(
            id=str(r.id),
            filename=r.original_filename,
            content_type=r.content_type,
            category=ALLOWED_TYPES.get(r.content_type, "text"),
            size_bytes=r.size_bytes,
            created_at=r.created_at,
        )
        for r in records
    ]
