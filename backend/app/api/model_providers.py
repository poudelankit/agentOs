"""Model Providers API — CRUD, health checks, circuit breaker control."""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models.model import Model
from app.models.model_provider import ModelProvider
from app.models.provider_health_state import ProviderHealthState
from app.models.user import User

router = APIRouter(prefix="/api/model-providers", tags=["providers"])


class ProviderCreateRequest(BaseModel):
    name: str
    provider_type: str
    base_url: str | None = None
    auth_type: str = "api_key"
    secret_ref: str
    config: dict = {}
    retry_policy: dict = {}
    rate_limit_policy: dict = {}
    circuit_breaker_policy: dict = {}
    fallback_provider_ids: list[str] = []


class ModelCreateRequest(BaseModel):
    model_name: str
    display_name: str | None = None
    context_window: int | None = None
    capabilities: dict = {}
    cost_profile: dict = {}


class DiscoveredModel(BaseModel):
    """Model info returned by the provider's own API."""
    model_name: str
    display_name: str | None = None
    context_window: int | None = None


class BulkImportRequest(BaseModel):
    """Import a batch of discovered models in one shot."""
    models: list[DiscoveredModel]


class ModelResponse(BaseModel):
    id: uuid.UUID
    provider_id: uuid.UUID
    model_name: str
    display_name: str | None
    context_window: int | None
    capabilities: dict
    cost_profile: dict
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class ProviderResponse(BaseModel):
    id: uuid.UUID
    name: str
    provider_type: str
    base_url: str | None
    auth_type: str
    secret_ref: str
    is_active: bool
    retry_policy: dict
    rate_limit_policy: dict
    circuit_breaker_policy: dict
    fallback_provider_ids: list
    created_at: datetime

    class Config:
        from_attributes = True


class HealthStateResponse(BaseModel):
    provider_id: uuid.UUID
    circuit_state: str
    failure_count: int
    success_count: int
    last_success_at: datetime | None
    last_failure_at: datetime | None
    cooldown_until: datetime | None

    class Config:
        from_attributes = True


@router.post("", response_model=ProviderResponse, status_code=201)
async def create_provider(
    body: ProviderCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    provider = ModelProvider(**body.model_dump())
    db.add(provider)
    await db.flush()

    # Init health state
    health = ProviderHealthState(provider_id=provider.id)
    db.add(health)
    return provider


@router.get("", response_model=list[ProviderResponse])
async def list_providers(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(ModelProvider).order_by(ModelProvider.name))
    return list(result.scalars().all())


@router.get("/{provider_id}", response_model=ProviderResponse)
async def get_provider(provider_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(ModelProvider).where(ModelProvider.id == provider_id))
    p = result.scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="Provider not found")
    return p


@router.get("/{provider_id}/health", response_model=HealthStateResponse)
async def get_provider_health(provider_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ProviderHealthState).where(ProviderHealthState.provider_id == provider_id)
    )
    health = result.scalar_one_or_none()
    if not health:
        raise HTTPException(status_code=404, detail="Health state not found")
    return health


@router.post("/{provider_id}/test")
async def test_provider(provider_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(ModelProvider).where(ModelProvider.id == provider_id))
    provider = result.scalar_one_or_none()
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    from app.providers.registry import provider_registry
    try:
        adapter = provider_registry.get_adapter(provider)
        ok = await adapter.health_check()
        return {"status": "ok" if ok else "failed", "provider": provider.name}
    except Exception as exc:
        return {"status": "error", "error": str(exc)}


@router.post("/{provider_id}/models", response_model=ModelResponse, status_code=201)
async def add_model(
    provider_id: uuid.UUID,
    body: ModelCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(ModelProvider).where(ModelProvider.id == provider_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Provider not found")
    model = Model(provider_id=provider_id, **body.model_dump())
    db.add(model)
    await db.flush()
    return model


@router.get("/{provider_id}/models", response_model=list[ModelResponse])
async def list_models(
    provider_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Model).where(Model.provider_id == provider_id))
    return list(result.scalars().all())


@router.get("/{provider_id}/discover", response_model=list[DiscoveredModel])
async def discover_models(
    provider_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Ask the provider's API what models are available.
    Returns a list of discovered models (not yet persisted).
    """
    result = await db.execute(select(ModelProvider).where(ModelProvider.id == provider_id))
    provider = result.scalar_one_or_none()
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")

    from app.providers.registry import provider_registry
    try:
        adapter = provider_registry.get_adapter(provider)
        discovered = await adapter.list_models()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to fetch models: {exc}") from exc

    # Filter out models already saved for this provider
    existing_result = await db.execute(select(Model).where(Model.provider_id == provider_id))
    existing_names = {m.model_name for m in existing_result.scalars().all()}

    return [
        DiscoveredModel(**d)
        for d in discovered
        if d["model_name"] not in existing_names
    ]


@router.post("/{provider_id}/models/bulk", response_model=list[ModelResponse], status_code=201)
async def bulk_import_models(
    provider_id: uuid.UUID,
    body: BulkImportRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Import multiple discovered models at once."""
    result = await db.execute(select(ModelProvider).where(ModelProvider.id == provider_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Provider not found")

    # Skip duplicates
    existing_result = await db.execute(select(Model).where(Model.provider_id == provider_id))
    existing_names = {m.model_name for m in existing_result.scalars().all()}

    created: list[Model] = []
    for m in body.models:
        if m.model_name in existing_names:
            continue
        record = Model(
            provider_id=provider_id,
            model_name=m.model_name,
            display_name=m.display_name,
            context_window=m.context_window,
        )
        db.add(record)
        created.append(record)

    await db.flush()
    return created


@router.post("/{provider_id}/circuit/open")
async def open_circuit(provider_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ProviderHealthState).where(ProviderHealthState.provider_id == provider_id)
    )
    health = result.scalar_one_or_none()
    if not health:
        raise HTTPException(status_code=404, detail="Health state not found")
    from datetime import datetime, timezone, timedelta
    health.circuit_state = "open"
    health.cooldown_until = datetime.now(timezone.utc) + timedelta(hours=1)
    return {"status": "circuit opened manually"}


@router.post("/{provider_id}/circuit/close")
async def close_circuit(provider_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ProviderHealthState).where(ProviderHealthState.provider_id == provider_id)
    )
    health = result.scalar_one_or_none()
    if not health:
        raise HTTPException(status_code=404, detail="Health state not found")
    health.circuit_state = "closed"
    health.failure_count = 0
    health.cooldown_until = None
    return {"status": "circuit closed manually"}
