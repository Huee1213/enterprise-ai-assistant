"""Add per-user monthly token quota and enforcement flag columns.

Revision ID: 0004_user_quota_columns
Revises: 0003_prototype_parity
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_user_quota_columns"
down_revision: str | None = "0003_prototype_parity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("monthly_token_quota", sa.Integer(), nullable=True))
    op.add_column(
        "users",
        sa.Column("quota_enforce", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("users", "quota_enforce")
    op.drop_column("users", "monthly_token_quota")
