"""add hook_source to analysis_results

Revision ID: 20260209_0002
Revises: 20260207_0001
Create Date: 2026-02-09 10:30:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20260209_0002"
down_revision = "20260207_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("analysis_results") as batch_op:
        batch_op.add_column(
            sa.Column(
                "hook_source",
                sa.String(length=32),
                nullable=False,
                server_default="none",
            )
        )

    with op.batch_alter_table("analysis_results") as batch_op:
        batch_op.alter_column("hook_source", server_default=None)


def downgrade() -> None:
    with op.batch_alter_table("analysis_results") as batch_op:
        batch_op.drop_column("hook_source")
