"""Add workspaces and prototype parity columns for users, messages, agent profiles, and mcp servers.

Revision ID: 0003_prototype_parity
Revises: 0002_platform_prompts_evals
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_prototype_parity"
down_revision: str | None = "0002_platform_prompts_evals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB() if is_pg else sa.JSON()
    json_list_default = sa.text("'[]'::jsonb") if is_pg else sa.text("'[]'")

    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(120), unique=True, nullable=False),
        sa.Column("slug", sa.String(80), unique=True, nullable=False),
        sa.Column("monthly_token_quota", sa.Integer(), nullable=False, server_default="68000000"),
        sa.Column("sso_conflict_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("fernet_mask_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("hitl_enforced", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )

    op.add_column(
        "users",
        sa.Column("department", sa.String(100), nullable=False, server_default="默认部门"),
    )

    op.add_column(
        "messages",
        sa.Column("model", sa.String(120), nullable=False, server_default=""),
    )
    op.add_column(
        "messages",
        sa.Column("hitl", json_type, nullable=True),
    )

    op.add_column(
        "agent_profiles",
        sa.Column("vector_weight", sa.Float(), nullable=False, server_default="0.65"),
    )
    op.add_column(
        "agent_profiles",
        sa.Column(
            "rerank_model", sa.String(120), nullable=False, server_default="bge-reranker-v2-m3"
        ),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("tools", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("hitl_tools", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("visibility", sa.String(80), nullable=False, server_default="全员默认"),
    )

    op.add_column(
        "mcp_servers",
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("hitl_tools", json_type, nullable=False, server_default=json_list_default),
    )


def downgrade() -> None:
    op.drop_column("mcp_servers", "hitl_tools")
    op.drop_column("mcp_servers", "latency_ms")

    op.drop_column("agent_profiles", "visibility")
    op.drop_column("agent_profiles", "hitl_tools")
    op.drop_column("agent_profiles", "tools")
    op.drop_column("agent_profiles", "rerank_model")
    op.drop_column("agent_profiles", "vector_weight")

    op.drop_column("messages", "hitl")
    op.drop_column("messages", "model")

    op.drop_column("users", "department")

    op.drop_table("workspaces")
