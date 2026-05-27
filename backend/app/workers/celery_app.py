"""
Celery application configuration.
Workers handle: run execution, webhook delivery, HITL timeouts.
"""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab
from celery.signals import worker_process_init

from app.config import settings


@worker_process_init.connect
def reset_db_pool(**kwargs):
    """
    Recreate the async SQLAlchemy engine with NullPool after Celery forks.
    Without this, asyncio Futures from the parent process end up attached
    to a different event loop than the one in the worker, causing:
        RuntimeError: got Future attached to a different loop
    """
    import asyncio
    from sqlalchemy.pool import NullPool
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
    import app.database as db_module

    asyncio.run(db_module.engine.dispose())

    new_engine = create_async_engine(
        settings.DATABASE_URL,
        poolclass=NullPool,
        echo=settings.DATABASE_ECHO,
    )
    db_module.engine = new_engine
    db_module.AsyncSessionLocal = async_sessionmaker(
        bind=new_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )

celery_app = Celery(
    "agentos",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.workers.run_worker",
        "app.workers.webhook_worker",
        "app.workers.timeout_worker",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_routes={
        "app.workers.run_worker.*": {"queue": "runs"},
        "app.workers.webhook_worker.*": {"queue": "webhooks"},
        "app.workers.timeout_worker.*": {"queue": "timeouts"},
    },
    beat_schedule={
        "process-hitl-timeouts": {
            "task": "app.workers.timeout_worker.process_expired_hitl_requests",
            "schedule": crontab(minute="*/2"),  # every 2 minutes
        },
        "process-webhook-retries": {
            "task": "app.workers.webhook_worker.process_pending_deliveries",
            "schedule": crontab(minute="*/1"),  # every minute
        },
    },
)
