# AgentOS — Progress

_Last updated: 2026-05-27_

---

## ✅ Done

### Infrastructure / DevOps
- `docker-compose.yml` — postgres (pgvector:pg16), redis, backend, 2 Celery workers, beat scheduler, frontend
  - Port remapping to avoid host clashes: postgres `54320:5432`, redis `63790:6379`
  - Worker + beat containers have `healthcheck: disable` (they don't serve HTTP)
  - Backend uses `scripts/start.sh`: `create_all` schema sync + `alembic stamp head` + uvicorn reload
- `backend/Dockerfile` — python:3.11-slim, uv pip install, non-root `appuser`
- `frontend/Dockerfile` — multi-stage (deps → builder → runner), npm ci, Next.js standalone output
- `.dockerignore` for both backend and frontend (keeps build context small)
- `.gitignore` covering Python, Node, Docker, IDE, secrets

### Backend
- **23 ORM models** fully defined: users, projects, project_members, agents, agent_prompt_versions,
  runs, tasks, agent_outputs, reviews, decisions, interrupts, hitl_requests, webhooks,
  webhook_deliveries, model_providers, models, embedding_models, provider_health_states,
  provider_call_logs, vector_memory, audit_logs, run_events, tool_calls
- **Alembic** — initial migration `0001_initial_schema.py` (pgvector + pgcrypto extensions, HNSW index
  on `vector_memory.embedding`); dev startup uses `Base.metadata.create_all` + `alembic stamp head`
  to avoid ALTER TABLE cast failures during early iteration
- **FastAPI async API** with all routers registered:
  - `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/refresh`
  - `/api/projects` CRUD + members
  - `/api/projects/{id}/agents` CRUD + prompt version history
  - `/api/projects/{id}/runs` CRUD + SSE stream (`/stream`) + event replay (`/events`)
  - `/api/projects/{id}/tasks`, `/reviews`, `/decisions`, `/memory`, `/hitl`
  - `/api/model-providers` CRUD + `/models` sub-resource + health + circuit control
  - `/api/webhooks` CRUD + deliveries
- **Auth / RBAC** — JWT HS256 (access 24h, refresh 30d); 5 project roles
  `owner > admin > editor > reviewer > viewer`; `ProjectPermission` dependency factory
- **Provider gateway** — circuit breaker (closed/open/half-open), tenacity exponential backoff,
  fallback routing; adapters for OpenAI, Anthropic, Gemini
- **SSE streaming** — `GET /api/runs/{id}/stream` (live), `GET /api/runs/{id}/events` (replay);
  `RunEventStore` + `SSEManager` with in-memory subscriber queues
- **Celery workers**:
  - `worker-runs` (queue `runs`, 4 concurrency) — run execution
  - `worker-ops` (queue `webhooks,timeouts`, 2 concurrency) — webhook delivery + HITL timeouts
  - `beat` — crontab: webhook retries every 1 min, HITL timeout scan every 2 min
  - `worker_process_init` signal recreates async engine with `NullPool` after fork (fixes asyncio loop conflict)
- **Webhook outbox** — `WebhookDelivery` rows, HMAC-SHA256 signing, retry schedule: 0s→60s→300s→900s→3600s
- **Prompt versioning** — every `system_prompt` change auto-creates `AgentPromptVersion`, bumps `agent.version`
- **HITL** — `expires_at` NOT NULL, `timeout_action` enum, auto-expire via Celery beat
- **Structlog JSON logging** configured
- **Test suite** (45 tests, all pass): `test_auth`, `test_projects`, `test_runs`, `test_hitl`, `test_providers`
  - SQLite + aiosqlite for tests, `uuid.UUID` adapter registered
  - `_enqueue_run` monkeypatched to avoid Redis dependency in tests

### Bug-fixes applied during bring-up
| # | File | Issue | Fix |
|---|------|-------|-----|
| 1 | `frontend/package.json` | `@radix-ui/react-badge` npm 404 | Removed |
| 2 | `frontend/components/runs/RunConsole.tsx` | `unknown && JSX` TS error | Changed to `!!` bool cast |
| 3 | `backend/.env` | pydantic-settings v2 CORS parse failure (comma list) | JSON array format |
| 4 | `backend/app/config.py` | `AnyHttpUrl` adds trailing slash → CORS preflight 400 | Changed to `list[str]` |
| 5 | `backend/app/main.py` | `str(o)` unnecessary with plain str | Simplified to direct pass |
| 6 | `backend/app/api/reviews.py` | `get_logger()` missing arg | Added `"reviews"` |
| 7 | `backend/app/api/tasks.py` | `get_logger()` missing arg | Added `"tasks"` |
| 8 | `backend/app/models/user.py` | Ambiguous FK on `User.project_memberships` | Added `foreign_keys` spec |
| 9 | `backend/app/auth/dependencies.py` | 403 instead of 404 for deleted project | Added project existence check |
| 10 | `backend/app/auth/jwt.py` | `payload["email"]` KeyError on refresh tokens | Made `email` optional |
| 11 | `backend/app/providers/base.py` | `retryable` attr missing on error classes | Added class-level bool |
| 12 | `backend/tests/conftest.py` | `uuid.UUID` not supported by aiosqlite | `sqlite3.register_adapter` |
| 13 | `backend/tests/conftest.py` | `execute_run.delay()` hangs (no Redis in tests) | `autouse` monkeypatch |
| 14 | `backend/tests/test_providers.py` | `adapter.complete()` wrong method name | Changed to `generate()` |
| 15 | `backend/tests/test_providers.py` | Circuit breaker test wrong API | Fixed to call `_record_failure` directly |
| 16 | `backend/tests/test_projects.py` | `"nonexistent-id"` non-UUID → 422 | `str(uuid.uuid4())` |
| 17 | `backend/tests/test_runs.py` | Same non-UUID issue | Same fix |
| 18 | `backend/tests/test_hitl.py` | Full rewrite — `uuid.UUID` objects, correct 400 status | Rewritten with `_make_hitl()` helper |
| 19 | `backend/pyproject.toml` | Hatchling can't find package dir | Added `[tool.hatch.build.targets.wheel]` |
| 20 | `backend/pyproject.toml` | `passlib 1.7.4` incompatible with `bcrypt>=4` | Pinned `bcrypt>=3.2.0,<4.0.0` |
| 21 | `backend/migrations/versions/0001_initial_schema.py` | `webhook_deliveries` column name mismatch | Fixed to match ORM model |
| 22 | `backend/workers/celery_app.py` | Asyncio loop crash after Celery fork | `worker_process_init` + `NullPool` |
| 23 | `backend/app/api/model_providers.py` | No endpoint to create `models` rows → agent FK violation | Added `POST /{id}/models`, `GET /{id}/models` |
| 24 | `docker-compose.yml` | Workers inherit Dockerfile `HEALTHCHECK` (port 8000) → always unhealthy | `healthcheck: disable: true` on workers/beat |

### Frontend
- Landing page, login, register (password strength meter)
- Authenticated app shell: sidebar nav, user display, sign-out
- Next.js middleware for route protection → `/login` redirect
- Projects list + create modal
- Project dashboard — 7 tabs: Overview, Runs, Agents, Approvals, Decisions, Memory, Team
- `RunConsole`: live SSE stream, expandable payloads, task board sidebar, pause/resume/cancel/interrupt, inline HITL approval
- Run detail page — full timeline + task cards
- Agents page — list, create, edit, delete, prompt version audit trail
- `AgentBuilderForm` — authority levels, tool toggles, memory access, final decision toggle
- `HitlQueue` — urgency indicators, expiry countdowns, approve/reject
- `MemoryExplorer` — status tabs, semantic search, promote/archive
- `ProviderHealthCard` — circuit state, test/open/reset controls
- Settings → Providers page — add providers with retry/circuit-breaker config
- Team tab — member list, invite modal

### Smoke test results (2026-05-27)
- ✅ `POST /api/auth/register` → JWT issued
- ✅ `POST /api/auth/login` → JWT issued
- ✅ `POST /api/projects` → project created
- ✅ `POST /api/model-providers` → provider created
- ✅ `POST /api/model-providers/{id}/models` → model entry created
- ✅ `POST /api/projects/{id}/agents` → agent created (v1, prompt hash stored)
- ✅ Frontend accessible at http://localhost:3000
- ✅ API docs at http://localhost:8000/docs
- ✅ Beat scheduler firing (webhook retries 1 min, HITL timeout scan 2 min)
- ✅ worker-ops processing HITL + webhook tasks without event loop errors
- ✅ Browser registration/login flow (CORS preflight 200 + `access-control-allow-origin` present)

---

## 🔴 Known Gaps

### Backend — Business Logic
- **Orchestrator run loop incomplete** — `run_worker.execute_run` only stubs planning + task execution.
  Review phase, decision loop (approve/reject/revise), and memory-commit phase are **not wired**.
  Runs go straight to `completed` without actual multi-agent orchestration.
- **Embedding generation not implemented** — `VectorMemory.embedding` stored as NULL; semantic search
  falls back to keyword only. Need to call an embedding model on memory creation.
- **No refresh token rotation** — `POST /api/auth/refresh` issues a new access token but does not
  invalidate the old refresh token (no token blacklist / family tracking).
- **No API rate limiting** — endpoints have no per-user or per-IP throttle.
- **`secret_ref` is plaintext** — model provider API keys stored as env var name strings; no secrets
  manager (Vault / AWS Secrets Manager) integration.
- **No stale run cleanup** — runs that crash mid-execution stay in non-terminal states forever.
- **Cost tracking** — `ProviderCallLog` schema exists but nothing writes cost data from responses.
- **No run retry / idempotency** — if a Celery worker crashes mid-run, no requeue / resume logic.

### Backend — API
- `GET /api/runs` has no filtering by status, date, or agent.
- No cursor/page pagination on any list endpoint (DoS risk at scale).
- `POST /api/auth/refresh` not covered by tests.
- `GET /api/projects/{id}/memory/search` returns keyword matches only; pgvector cosine query not active.

### Frontend
- **TypeScript strict check not run** — `npm run typecheck` likely has errors / implicit `any`.
- **No error boundaries** — unhandled React errors crash the full page tree.
- **No loading skeletons** on most pages (only projects list has one).
- **Decisions tab** has no "create decision" UI — decisions only flow from agent runs.
- **Webhook management UI missing** — backend CRUD exists but no frontend page.
- **No pagination** — all list queries fetch everything.
- **Mobile layout untested**.
- **"New Run" button not wired** — Runs tab has no trigger to `POST /api/projects/{id}/runs`.

### Infrastructure
- No production `docker-compose.override.yml` (no TLS, no reverse proxy / nginx).
- **Alembic migration workflow needs to replace `create_all`** before any further schema changes.
  Current `start.sh` uses `Base.metadata.create_all` — must switch to `alembic upgrade head`.
- Tests cover SQLite only — Postgres-specific behaviour (pgvector cosine search, UUID coercion) untested.
- No CI/CD pipeline.

---

## 🟡 To Do Next (Priority Order)

### 1. Wire the orchestrator run loop ⭐ highest value
Complete `backend/app/workers/run_worker.py`:
- After task execution → pick reviewer agent → call provider → check verdict
- `needs_revision`: loop back (max N retries), record `Review` row
- `approved`: record `Decision` row, advance run state machine
- Final step: commit significant outputs to `VectorMemory`
- Test end-to-end with a real provider key

### 2. "New Run" button on frontend
Wire `POST /api/projects/{id}/runs` from the Runs tab (goal + optional agent_ids).
`RunConsole` SSE stream is already built — just needs the trigger.

### 3. Switch to proper Alembic migrations
- Generate `0002_xxx.py` via `alembic revision --autogenerate`
- Update `scripts/start.sh` to use `alembic upgrade head`
- Required before any further schema changes

### 4. TypeScript typecheck pass
```bash
cd frontend && npm run typecheck
```
Fix errors. Prevents runtime surprises in the browser.

### 5. Implement vector search
- On `POST /api/projects/{id}/memory` — generate embedding via `text-embedding-3-small`
- Store in `vector_memory.embedding` (vector(1536))
- Update search endpoint to use pgvector cosine operator

### 6. Error boundaries + loading skeletons
- Wrap page trees in `<ErrorBoundary fallback={<ErrorPage />}>`
- Add `<Skeleton />` loaders on Agents, Runs, Memory, Team tabs

### 7. Webhook management UI
Add a Webhooks tab to the project dashboard (backend CRUD already done).

### 8. Pagination
Add `?page=&limit=` to list endpoints backend-side; hook up infinite scroll or page controls.

### 9. Refresh token rotation + logout blacklist
- Redis set of issued JTIs
- On refresh: issue new pair, invalidate old
- On logout: add token to blocklist

### 10. Production hardening
- `docker-compose.prod.yml` with nginx reverse proxy + TLS
- Rate limiting (`slowapi` on register, login, run creation)
- Secrets manager integration for `secret_ref`
- GitHub Actions CI: `pytest`, `npm run typecheck`, `docker build`
