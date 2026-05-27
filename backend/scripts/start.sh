#!/bin/sh
# AgentOS backend startup — runs Alembic migrations then starts uvicorn.
#
# We run `alembic upgrade head` on every start so that any new migration files
# are applied automatically.  This is safe because Alembic is idempotent —
# it skips revisions that have already been applied.
#
# Extensions (pgvector, pgcrypto) are handled by the initial migration.

set -e

echo "==> Running database migrations…"
alembic upgrade head

echo "==> Starting API server…"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
