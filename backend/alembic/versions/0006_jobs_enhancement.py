"""Add retry_count, cancel_requested, and metadata columns to background_jobs.

Revision ID: 0006_jobs_enhancement
Revises: 0005_evals_enhancement
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_jobs_enhancement"
down_revision: str | None = "0005_evals_enhancement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB() if is_pg else sa.JSON()
    json_obj_default = sa.text("'{}'::jsonb") if is_pg else sa.text("'{}'")

    op.add_column(
        "background_jobs",
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "background_jobs",
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "background_jobs",
        sa.Column("metadata", json_type, nullable=False, server_default=json_obj_default),
    )


def downgrade() -> None:
    op.drop_column("background_jobs", "metadata")
    op.drop_column("background_jobs", "cancel_requested")
    op.drop_column("background_jobs", "retry_count")
