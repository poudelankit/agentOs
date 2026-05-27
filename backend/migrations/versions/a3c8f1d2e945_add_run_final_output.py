"""add run final_output column

Revision ID: a3c8f1d2e945
Revises: 66fa029dfaa7
Create Date: 2026-05-27 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = "a3c8f1d2e945"
down_revision = "66fa029dfaa7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("runs", sa.Column("final_output", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("runs", "final_output")
