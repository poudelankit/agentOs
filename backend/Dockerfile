FROM python:3.11-slim

WORKDIR /app

# System deps (libpq for asyncpg/psycopg2, curl for healthcheck)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Fast installer
RUN pip install --no-cache-dir uv

# ── Dependency layer (cached unless pyproject.toml changes) ──────────────────
COPY pyproject.toml ./
# Install runtime deps; app code is volume-mounted in dev, COPY'd in prod
RUN uv pip install --system --no-cache ".[dev]"

# ── Application layer ─────────────────────────────────────────────────────────
COPY . .

RUN adduser --disabled-password --gecos "" appuser && chown -R appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
