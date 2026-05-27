"""Initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-05-26 00:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── pgvector extension ──────────────────────────────────────────────────────
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    # ── users ────────────────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.Text, nullable=True),
        sa.Column("display_name", sa.String(255), nullable=True),
        sa.Column("external_auth_provider", sa.String(50), nullable=True),
        sa.Column("external_auth_subject", sa.Text, nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("is_superuser", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_email", "users", ["email"])

    # ── model_providers ──────────────────────────────────────────────────────────
    op.create_table(
        "model_providers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("provider_type", sa.String(50), nullable=False),
        sa.Column("base_url", sa.Text, nullable=True),
        sa.Column("auth_type", sa.String(50), nullable=False, server_default="api_key"),
        sa.Column("secret_ref", sa.Text, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("retry_policy", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("rate_limit_policy", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("circuit_breaker_policy", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("fallback_provider_ids", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # ── models ───────────────────────────────────────────────────────────────────
    op.create_table(
        "models",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("provider_id", sa.String(36), nullable=False),
        sa.Column("model_name", sa.String(255), nullable=False),
        sa.Column("capabilities", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("cost_profile", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("context_window", sa.Integer, nullable=False, server_default="128000"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["provider_id"], ["model_providers.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("provider_id", "model_name", name="uq_models_provider_model"),
    )

    # ── projects ─────────────────────────────────────────────────────────────────
    op.create_table(
        "projects",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("goal", sa.Text, nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("final_decider_type", sa.String(20), nullable=False, server_default="human"),
        sa.Column("final_decider_agent_id", sa.String(36), nullable=True),
        sa.Column("final_decider_user_id", sa.String(36), nullable=True),
        sa.Column("owner_user_id", sa.String(36), nullable=True),
        sa.Column("decision_policy", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("review_policy", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("cost_policy", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["owner_user_id"], ["users.id"], ondelete="SET NULL", use_alter=True, name="fk_projects_owner"
        ),
    )
    op.create_index("ix_projects_owner", "projects", ["owner_user_id"])

    # ── project_members ───────────────────────────────────────────────────────────
    op.create_table(
        "project_members",
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("permissions", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("invited_by_user_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("project_id", "user_id"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )

    # ── agents (without circular FK first) ───────────────────────────────────────
    op.create_table(
        "agents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("authority_level", sa.String(20), nullable=False, server_default="worker"),
        sa.Column("model_id", sa.String(36), nullable=True),
        sa.Column("system_prompt", sa.Text, nullable=False, server_default=""),
        sa.Column("tools_allowed", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("memory_access_level", sa.String(20), nullable=False, server_default="read"),
        sa.Column("can_make_final_decision", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("current_prompt_version_id", sa.String(36), nullable=True),
        sa.Column("prompt_hash", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["model_id"], ["model_providers.id"], ondelete="SET NULL"
        ),
    )
    op.create_index("ix_agents_project", "agents", ["project_id"])

    # ── agent_prompt_versions ─────────────────────────────────────────────────────
    op.create_table(
        "agent_prompt_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("agent_id", sa.String(36), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("system_prompt", sa.Text, nullable=False),
        sa.Column("prompt_hash", sa.String(64), nullable=False),
        sa.Column("changed_by_user_id", sa.String(36), nullable=True),
        sa.Column("change_reason", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("agent_id", "version", name="uq_agent_prompt_versions"),
    )

    # Add circular FK: agents.current_prompt_version_id → agent_prompt_versions.id
    op.create_foreign_key(
        "fk_agents_current_prompt_version",
        "agents",
        "agent_prompt_versions",
        ["current_prompt_version_id"],
        ["id"],
        use_alter=True,
    )
    # Add circular FK: projects.final_decider_agent_id → agents.id
    op.create_foreign_key(
        "fk_projects_final_decider_agent",
        "projects",
        "agents",
        ["final_decider_agent_id"],
        ["id"],
        use_alter=True,
    )

    # ── runs ─────────────────────────────────────────────────────────────────────
    op.create_table(
        "runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("user_request", sa.Text, nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="created"),
        sa.Column("current_phase", sa.String(50), nullable=True),
        sa.Column("state_snapshot", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("created_by_user_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_runs_project_status", "runs", ["project_id", "status"])

    # ── tasks ─────────────────────────────────────────────────────────────────────
    op.create_table(
        "tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("objective", sa.Text, nullable=False),
        sa.Column("assigned_agent_id", sa.String(36), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("priority", sa.String(10), nullable=False, server_default="medium"),
        sa.Column("sequence_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("constraints", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("acceptance_criteria", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("timeout_action", sa.String(50), nullable=False, server_default="pause_run"),
        sa.Column("escalated_to_user_id", sa.String(36), nullable=True),
        sa.Column("timed_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_agent_id"], ["agents.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_tasks_run", "tasks", ["run_id"])

    # ── agent_outputs ─────────────────────────────────────────────────────────────
    op.create_table(
        "agent_outputs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("task_id", sa.String(36), nullable=False),
        sa.Column("agent_id", sa.String(36), nullable=True),
        sa.Column("output", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("confidence", sa.Float, nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("deviation_flags", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("agent_version", sa.Integer, nullable=True),
        sa.Column("agent_prompt_version_id", sa.String(36), nullable=True),
        sa.Column("model_provider_id", sa.String(36), nullable=True),
        sa.Column("model_name_used", sa.String(255), nullable=True),
        sa.Column("system_prompt_hash", sa.String(64), nullable=True),
        sa.Column("context_pack_hash", sa.String(64), nullable=True),
        sa.Column("output_schema_version", sa.String(20), nullable=True),
        sa.Column("raw_response_ref", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_agent_outputs_task", "agent_outputs", ["task_id"])

    # ── reviews ───────────────────────────────────────────────────────────────────
    op.create_table(
        "reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("output_id", sa.String(36), nullable=False),
        sa.Column("reviewer_agent_id", sa.String(36), nullable=True),
        sa.Column("reviewer_user_id", sa.String(36), nullable=True),
        sa.Column("review_type", sa.String(20), nullable=False, server_default="automated"),
        sa.Column("verdict", sa.String(20), nullable=False),
        sa.Column("score", sa.Float, nullable=True),
        sa.Column("issues", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("required_changes", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["output_id"], ["agent_outputs.id"], ondelete="CASCADE"),
    )

    # ── decisions ─────────────────────────────────────────────────────────────────
    op.create_table(
        "decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("run_id", sa.String(36), nullable=True),
        sa.Column("task_id", sa.String(36), nullable=True),
        sa.Column("decider_type", sa.String(20), nullable=False),
        sa.Column("decider_id", sa.String(36), nullable=False),
        sa.Column("decision", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="approved"),
        sa.Column("override_of_decision_id", sa.String(36), nullable=True),
        sa.Column("changes_to_official_memory", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_decisions_project", "decisions", ["project_id"])

    # ── memory_items ──────────────────────────────────────────────────────────────
    op.create_table(
        "memory_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("source_type", sa.String(50), nullable=False),
        sa.Column("source_id", sa.String(36), nullable=True),
        sa.Column("memory_status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("title", sa.String(500), nullable=True),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("metadata_", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_memory_items_project_status", "memory_items", ["project_id", "memory_status"])

    # ── embedding_models ──────────────────────────────────────────────────────────
    op.create_table(
        "embedding_models",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("provider_id", sa.String(36), nullable=False),
        sa.Column("model_name", sa.String(255), nullable=False),
        sa.Column("dimension", sa.Integer, nullable=False),
        sa.Column("distance_metric", sa.String(20), nullable=False, server_default="cosine"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["provider_id"], ["model_providers.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("provider_id", "model_name", name="uq_embedding_models_provider_name"),
    )

    # ── vector_memory ─────────────────────────────────────────────────────────────
    op.create_table(
        "vector_memory",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("source_type", sa.String(50), nullable=False),
        sa.Column("source_id", sa.String(36), nullable=True),
        sa.Column("memory_status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("embedding_model_id", sa.String(36), nullable=True),
        # Store as text for now; HNSW index added separately after column type is set
        sa.Column("embedding", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_vector_memory_project_status", "vector_memory", ["project_id", "memory_status"])

    # Convert embedding column to vector(1536) after table creation
    op.execute("ALTER TABLE vector_memory ALTER COLUMN embedding TYPE vector(1536) USING embedding::vector(1536)")
    op.execute("CREATE INDEX ix_vector_memory_embedding ON vector_memory USING hnsw (embedding vector_cosine_ops)")

    # ── hitl_requests ─────────────────────────────────────────────────────────────
    op.create_table(
        "hitl_requests",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("run_id", sa.String(36), nullable=True),
        sa.Column("task_id", sa.String(36), nullable=True),
        sa.Column("request_type", sa.String(50), nullable=False),
        sa.Column("requested_by_type", sa.String(20), nullable=False),
        sa.Column("requested_by_id", sa.String(36), nullable=False),
        sa.Column("assigned_to_user_id", sa.String(36), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("prompt", sa.Text, nullable=False),
        sa.Column("context_data", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("timeout_action", sa.String(50), nullable=False, server_default="pause_run"),
        sa.Column("resolved_by_user_id", sa.String(36), nullable=True),
        sa.Column("resolution_payload", postgresql.JSONB, nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_hitl_requests_status_expires", "hitl_requests", ["status", "expires_at"])
    op.create_index("ix_hitl_requests_project", "hitl_requests", ["project_id"])

    # ── interrupts ────────────────────────────────────────────────────────────────
    op.create_table(
        "interrupts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), nullable=False),
        sa.Column("interrupt_type", sa.String(50), nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("priority", sa.String(10), nullable=False, server_default="normal"),
        sa.Column("requires_replan", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("impact_analysis", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("timeout_action", sa.String(50), nullable=False, server_default="pause_run"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], ondelete="CASCADE"),
    )

    # ── run_events ────────────────────────────────────────────────────────────────
    op.create_table(
        "run_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("sequence", sa.BigInteger, nullable=False),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("actor_type", sa.String(20), nullable=False, server_default="system"),
        sa.Column("actor_id", sa.String(36), nullable=True),
        sa.Column("payload", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("run_id", "sequence", name="uq_run_events_sequence"),
    )
    op.create_index("ix_run_events_run_sequence", "run_events", ["run_id", "sequence"])
    op.create_index("ix_run_events_project_type", "run_events", ["project_id", "event_type"])

    # ── webhook_endpoints ─────────────────────────────────────────────────────────
    op.create_table(
        "webhook_endpoints",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("secret_ref", sa.Text, nullable=True),
        sa.Column("events", postgresql.JSONB, nullable=False, server_default='["*"]'),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("headers", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("retry_policy", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
    )

    # ── webhook_deliveries ────────────────────────────────────────────────────────
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("webhook_id", sa.String(36), nullable=False),
        sa.Column("run_event_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("attempt_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("response_status", sa.Integer, nullable=True),
        sa.Column("response_body", sa.Text, nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("request_body", sa.Text, nullable=True),
        sa.Column("request_headers", sa.Text, nullable=True),
        sa.Column("idempotency_key", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["webhook_id"], ["webhook_endpoints.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_event_id"], ["run_events.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("webhook_id", "run_event_id", name="uq_webhook_deliveries"),
    )
    op.create_index("ix_webhook_deliveries_status_next", "webhook_deliveries", ["status", "next_attempt_at"])

    # ── audit_logs ────────────────────────────────────────────────────────────────
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=True),
        sa.Column("actor_type", sa.String(20), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("resource_type", sa.String(50), nullable=True),
        sa.Column("resource_id", sa.String(36), nullable=True),
        sa.Column("details", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_audit_logs_project_created", "audit_logs", ["project_id", "created_at"])
    op.create_index("ix_audit_logs_actor", "audit_logs", ["actor_type", "actor_id"])

    # ── provider_health_states ────────────────────────────────────────────────────
    op.create_table(
        "provider_health_states",
        sa.Column("provider_id", sa.String(36), primary_key=True),
        sa.Column("circuit_state", sa.String(20), nullable=False, server_default="closed"),
        sa.Column("failure_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("success_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_failure_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["provider_id"], ["model_providers.id"], ondelete="CASCADE"),
    )

    # ── provider_call_logs ────────────────────────────────────────────────────────
    op.create_table(
        "provider_call_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("provider_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("attempt_number", sa.Integer, nullable=False, server_default="1"),
        sa.Column("latency_ms", sa.Integer, nullable=True),
        sa.Column("prompt_tokens", sa.Integer, nullable=True),
        sa.Column("completion_tokens", sa.Integer, nullable=True),
        sa.Column("estimated_cost", sa.Numeric(10, 6), nullable=True),
        sa.Column("error_code", sa.String(50), nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["provider_id"], ["model_providers.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_provider_call_logs_provider", "provider_call_logs", ["provider_id", "created_at"])

    # ── messages ──────────────────────────────────────────────────────────────────
    op.create_table(
        "messages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), nullable=True),
        sa.Column("message_type", sa.String(50), nullable=False),
        sa.Column("from_type", sa.String(20), nullable=False),
        sa.Column("from_id", sa.String(36), nullable=False),
        sa.Column("to_type", sa.String(20), nullable=False),
        sa.Column("to_id", sa.String(36), nullable=False),
        sa.Column("payload", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("status", sa.String(20), nullable=False, server_default="sent"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_messages_run", "messages", ["run_id"])

    # ── tool_registry ─────────────────────────────────────────────────────────────
    op.create_table(
        "tool_registry",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("input_schema", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("output_schema", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("permission_level", sa.String(50), nullable=False, server_default="safe_read"),
        sa.Column("requires_human_approval", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("allowed_authority_levels", postgresql.JSONB, nullable=False, server_default='["worker","reviewer","super"]'),
        sa.Column("tool_class", sa.String(255), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("name", name="uq_tool_registry_name"),
    )


def downgrade() -> None:
    # Drop in reverse order (respecting foreign key constraints)
    op.drop_table("tool_registry")
    op.drop_table("messages")
    op.drop_table("provider_call_logs")
    op.drop_table("provider_health_states")
    op.drop_table("audit_logs")
    op.drop_table("webhook_deliveries")
    op.drop_table("webhook_endpoints")
    op.drop_table("run_events")
    op.drop_table("interrupts")
    op.drop_table("hitl_requests")
    op.drop_table("vector_memory")
    op.drop_table("embedding_models")
    op.drop_table("memory_items")
    op.drop_table("decisions")
    op.drop_table("reviews")
    op.drop_table("agent_outputs")
    op.drop_table("tasks")
    op.drop_table("runs")
    # Drop circular FK before dropping tables
    op.drop_constraint("fk_projects_final_decider_agent", "projects", type_="foreignkey")
    op.drop_constraint("fk_agents_current_prompt_version", "agents", type_="foreignkey")
    op.drop_table("agent_prompt_versions")
    op.drop_table("agents")
    op.drop_table("project_members")
    op.drop_constraint("fk_projects_owner", "projects", type_="foreignkey")
    op.drop_table("projects")
    op.drop_table("models")
    op.drop_table("model_providers")
    op.drop_table("users")
