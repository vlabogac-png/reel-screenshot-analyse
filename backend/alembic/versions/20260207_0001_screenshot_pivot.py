"""screenshot pivot schema

Revision ID: 20260207_0001
Revises:
Create Date: 2026-02-07 18:00:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20260207_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == "postgresql":
        op.execute("ALTER TYPE artifacttype ADD VALUE IF NOT EXISTS 'SOURCE_IMAGE'")

    with op.batch_alter_table("analysis_jobs") as batch_op:
        batch_op.alter_column("instagram_url", existing_type=sa.Text(), nullable=True)
        batch_op.add_column(sa.Column("source_type", sa.String(length=64), nullable=False, server_default="image_upload"))
        batch_op.add_column(sa.Column("source_name", sa.String(length=512), nullable=False, server_default="legacy-source"))
        batch_op.add_column(sa.Column("source_mime_type", sa.String(length=128), nullable=False, server_default="image/jpeg"))
        batch_op.add_column(sa.Column("source_size_bytes", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("source_width", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("source_height", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("criteria_text", sa.Text(), nullable=True))

    with op.batch_alter_table("analysis_results") as batch_op:
        batch_op.add_column(sa.Column("criteria_text_used", sa.Text(), nullable=True))

    with op.batch_alter_table("analysis_jobs") as batch_op:
        batch_op.alter_column("source_type", server_default=None)
        batch_op.alter_column("source_name", server_default=None)
        batch_op.alter_column("source_mime_type", server_default=None)
        batch_op.alter_column("source_size_bytes", server_default=None)
        batch_op.alter_column("source_width", server_default=None)
        batch_op.alter_column("source_height", server_default=None)


def downgrade() -> None:
    with op.batch_alter_table("analysis_results") as batch_op:
        batch_op.drop_column("criteria_text_used")

    with op.batch_alter_table("analysis_jobs") as batch_op:
        batch_op.drop_column("criteria_text")
        batch_op.drop_column("source_height")
        batch_op.drop_column("source_width")
        batch_op.drop_column("source_size_bytes")
        batch_op.drop_column("source_mime_type")
        batch_op.drop_column("source_name")
        batch_op.drop_column("source_type")
        batch_op.alter_column("instagram_url", existing_type=sa.Text(), nullable=False)

    # Enum value SOURCE_IMAGE is not removed in downgrade for PostgreSQL.
