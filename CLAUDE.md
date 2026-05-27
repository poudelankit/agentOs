# AgentOS — Claude Code Guide

Production multi-agent orchestration platform. Model-agnostic, RBAC-protected, streaming-enabled.

---

## Repo structure

```
agentos/
├── backend/              # Python 3.11 + FastAPI async API
│   ├── app/
│   │   ├── api/          # FastAPI routers (one file per resource)
│   │   ├── auth/         # JWT + RBAC dependencies
│   │   ├── config.py     # Settings (pydantic-settings, .env)
│   │   ├── database.py   # Async SQLAlchemy engine + get_db()
│   │   ├── events/       # SSE manager, run event store, webhook dispatcher
│   │   ├── models/       # SQLAlchemy ORM models
│   │   ├── orchestrator/ # Agent runner, context pack builder
│   │   ├── providers/    # Model adapters + circuit-breaker gateway
│   │   ├── security/     # Tool permission checks
│   │   ├── telemetry/    # Structlog JSON logger
│   │   └── workers/      # Celery tasks (runs, webhooks, timeouts)
│   ├── migrations/       # Alembic migrations (async)
│   │   └── versions/0001_initial_schema.py
│   ├── tests/            # pytest-asyncio test suites
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/             # Next.js 15 + React 19 + TypeScript
│   ├── app/              # Next.js App Router pages
│   ├── components/       # Reusable React components
│   ├── lib/              # API client (api.ts), utils (utils.ts)
│   ├── stores/           # Zustand auth store
│   ├── Dockerfile
│   └── next.config.ts
├── docker-compose.yml    # Full stack (postgres, redis, backend, frontend, workers)
└── agentOs/              # Architecture blueprint & design docs
    └── agentos_general_repo_blueprint_v3.md
```

---

## Development setup

### Prerequisites
- Docker + Docker Compose v2
- Python 3.11 (for local backend dev)
- Node.js 20 (for local frontend dev)

### Start everything with Docker Compose
```bash
cd /home/pcx-101/PROJECTS/agentos
docker compose up --build
```
Services:
- Frontend: http://localhost:3000
- Backend API: http://localhost:8000 (docs at /docs)
- Postgres: localhost:5432
- Redis: localhost:6379

### Local backend dev (without Docker)
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env  # then fill in values

# Apply migrations
alembic upgrade head

# Run API
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Run workers (separate terminals)
celery -A app.workers.celery_app worker -Q runs -c 4 --loglevel=info
celery -A app.workers.celery_app worker -Q webhooks,timeouts -c 2 --loglevel=info
celery -A app.workers.celery_app beat --loglevel=info
```

### Local frontend dev
```bash
cd frontend
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

---

## Environment variables

Copy `backend/.env.example` to `backend/.env`. Key variables:

| Variable | Description | Required |
|---|---|---|
| `DATABASE_URL` | Async postgres URL (`postgresql+asyncpg://...`) | ✅ |
| `REDIS_URL` | Redis URL | ✅ |
| `SECRET_KEY` | JWT signing secret (≥32 chars, random) | ✅ |
| `OPENAI_API_KEY` | OpenAI key | Optional |
| `ANTHROPIC_API_KEY` | Anthropic key | Optional |
| `GEMINI_API_KEY` | Google Gemini key | Optional |
| `WEBHOOK_SIGNING_SECRET` | HMAC-SHA256 secret for webhooks | Optional |
| `APP_ENV` | `development` / `staging` / `production` | ✅ |

---

## Database migrations

```bash
# Generate a new migration (after model changes)
cd backend
alembic revision --autogenerate -m "description"

# Apply pending migrations
alembic upgrade head

# Rollback one step
alembic downgrade -1

# View migration history
alembic history --verbose
```

**Important:** The initial migration (`0001_initial_schema.py`) enables `pgvector` and `pgcrypto` extensions and creates an HNSW index on the `vector_memory.embedding` column.

---

## Architecture: key patterns

### Auth & RBAC
- JWT Bearer tokens (access: 24h, refresh: 30d)
- 5 project roles: `owner > admin > editor > reviewer > viewer`
- `ProjectPermission("edit")` dependency factory in `app/auth/dependencies.py`
- Owner role gets `["*"]` permissions (matches any check)

### Provider gateway (circuit breaker)
```
ProviderGateway.call()
  → Check ProviderHealthState.circuit_state
  → Closed: try with tenacity exponential backoff
  → Open: raise immediately or try fallback
  → Half-open: allow one probe request
  → Record success/failure → update ProviderHealthState
```
Config per provider: `circuit_breaker_policy = {"failure_threshold": 5, "cooldown_seconds": 60}`

### Run state machine
`created → planning → plan_review → task_assignment → agent_execution → review → decision_pending → approved → memory_commit → completed`

Also: `paused_by_human`, `interrupted`, `cancelled`, `failed`

### SSE streaming
- `GET /api/runs/{id}/stream` — live events (token passed as `?token=` query param)
- `GET /api/runs/{id}/events` — replay historical events with `?after_sequence=N`
- `RunEventStore.append_event()` writes `RunEvent` rows (sequence is monotonic per run)
- `SSEManager` holds in-memory subscriber queues; broadcasts to all subscribers

### HITL SLA
- Every `HitlRequest` has a mandatory `expires_at` and `timeout_action`
- `process_expired_hitl_requests` Celery task scans every 2 minutes
- Actions: `auto_reject` / `pause_run` / `escalate_to_owner` / `fallback_to_super_agent` / `archive_run`

### Webhook delivery
- Outbox pattern: create `WebhookDelivery` rows, deliver via Celery worker
- HMAC-SHA256 signature in `X-AgentOS-Signature` header
- Retry schedule: 0s → 60s → 300s → 900s → 3600s (5 attempts)

---

## Testing

```bash
cd backend
pytest tests/ -v

# Run with coverage
pytest tests/ --cov=app --cov-report=html

# Run specific test file
pytest tests/test_auth.py -v

# Run tests that match a keyword
pytest tests/ -k "provider" -v
```

Test database uses SQLite (async) via `pytest-asyncio` + `aiosqlite`. Set `DATABASE_URL=sqlite+aiosqlite:///./test.db` in test env.

---

## Adding a new API endpoint

1. Create/add to `backend/app/api/<resource>.py`
2. Add Pydantic schemas inline (or in `app/schemas/`)
3. Register router in `backend/app/main.py`
4. Write migration if new DB table needed

Example pattern (from `app/api/decisions.py`):
```python
router = APIRouter(prefix="/api", tags=["decisions"])

@router.get("/projects/{project_id}/decisions", response_model=list[DecisionRead])
async def list_decisions(
    project_id: str,
    _: None = Depends(ProjectPermission("view")),  # RBAC
    db: AsyncSession = Depends(get_db),
):
    ...
```

---

## Adding a new frontend page

Pages live in `frontend/app/<path>/page.tsx` (Next.js App Router).

Pattern:
```tsx
"use client";
import { useQuery } from "@tanstack/react-query";
import { someApi } from "@/lib/api";

export default function MyPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["my-resource"],
    queryFn: someApi.list,
  });
  ...
}
```

---

## Common gotchas

1. **Circular FKs** — `agents ↔ agent_prompt_versions` and `projects ↔ agents` use `use_alter=True` FKs. Don't add new circular FKs without the same pattern.
2. **pgvector** — `VectorMemory.embedding` is `vector(1536)`. The HNSW index is in the migration, not the model definition (can't set fixed dimension in SQLAlchemy column declaration).
3. **Celery async** — Tasks in `run_worker.py` call `asyncio.run()` around async coroutines. Do NOT nest `asyncio.run()` calls.
4. **SSE auth** — `EventSource` doesn't support custom headers. Token goes as `?token=` query param. The backend SSE endpoint reads `request.query_params["token"]`.
5. **HITL `expires_at` required** — `HitlRequest.expires_at` is NOT NULL. Always provide it. Default is `settings.DEFAULT_HITL_TIMEOUT_MINUTES` (1440 = 24h).
6. **Prompt versioning** — Agents track `version` (integer) and `current_prompt_version_id`. When `system_prompt` changes, `agents.py` router automatically creates a new `AgentPromptVersion` row and bumps `agent.version`.
