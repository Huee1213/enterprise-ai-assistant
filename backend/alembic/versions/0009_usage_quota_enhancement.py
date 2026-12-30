"""Add workspace quota/budget policy columns, department_quotas, and model_pricing_rules.

Revision ID: 0009_usage_quota_enhancement
Revises: 0008_logs_trace_enhancement
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_usage_quota_enhancement"
down_revision: str | None = "0008_logs_trace_enhancement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column("quota_enforce", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "workspaces",
        sa.Column("monthly_budget_usd", sa.Float(), nullable=True),
    )
    op.add_column(
        "workspaces",
        sa.Column("quota_alert_threshold", sa.Integer(), nullable=False, server_default="80"),
    )

    op.create_table(
        "department_quotas",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("department", sa.String(100), nullable=False, unique=True),
        sa.Column("monthly_token_quota", sa.Integer(), nullable=True),
        sa.Column("monthly_budget_usd", sa.Float(), nullable=True),
        sa.Column("quota_enforce", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("alert_threshold", sa.Integer(), nullable=False, server_default="80"),
        sa.Column("note", sa.String(240), nullable=False, server_default=""),
        sa.Column("updated_by", sa.String(100), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_department_quotas_department", "department_quotas", ["department"])

    op.create_table(
        "model_pricing_rules",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("model_pattern", sa.String(120), nullable=False, unique=True),
        sa.Column("display_name", sa.String(120), nullable=False, server_default=""),
        sa.Column("provider", sa.String(40), nullable=False, server_default=""),
        sa.Column("input_price_per_m", sa.Float(), nullable=False, server_default="0"),
        sa.Column("output_price_per_m", sa.Float(), nullable=False, server_default="0"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_by", sa.String(100), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_model_pricing_rules_model_pattern", "model_pricing_rules", ["model_pattern"])


def downgrade() -> None:
    op.drop_index("ix_model_pricing_rules_model_pattern", table_name="model_pricing_rules")
    op.drop_table("model_pricing_rules")
    op.drop_index("ix_department_quotas_department", table_name="department_quotas")
    op.drop_table("department_quotas")
    op.drop_column("workspaces", "quota_alert_threshold")
    op.drop_column("workspaces", "monthly_budget_usd")
    op.drop_column("workspaces", "quota_enforce")
