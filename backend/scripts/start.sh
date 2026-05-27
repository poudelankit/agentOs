#!/bin/sh
# AgentOS backend startup — creates DB schema and starts uvicorn.
#
# In development we create/update the schema directly from SQLAlchemy models
# so it always matches the code, then stamp Alembic so `alembic history` is
# consistent.  In production, swap this for `alembic upgrade head`.

set -e

echo "==> Setting up database schema…"
python3 - <<'PYEOF'
import asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app.config import settings
import app.models  # noqa — ensures all models are registered

async def setup():
    from app.database import engine, Base
    async with engine.begin() as conn:
        # Enable required extensions
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
        # Create all tables that don't exist yet
        await conn.run_sync(Base.metadata.create_all)
    print("Schema OK")

asyncio.run(setup())
PYEOF

# Stamp Alembic so history commands reflect the current state
echo "==> Stamping Alembic…"
alembic stamp head 2>/dev/null || true

echo "==> Starting API server…"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
