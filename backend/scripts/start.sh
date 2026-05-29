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

echo "==> Pre-pulling sandbox runtime images (background)…"
# Pull in background so API starts immediately; images are ready for first use
(docker pull python:3.11-alpine > /dev/null 2>&1 && echo "  ✓ python:3.11-alpine") &
(docker pull node:20-alpine     > /dev/null 2>&1 && echo "  ✓ node:20-alpine")     &
(docker pull alpine:3.19        > /dev/null 2>&1 && echo "  ✓ alpine:3.19")         &

echo "==> Starting API server…"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
