"""Enhance mcp_servers table with category, auth_type, tool_prefix, disabled_tools, resources, prompts, server_info, and tags.

Revision ID: 0010_mcp_connectors_enhancement
Revises: 0009_usage_quota_enhancement
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_mcp_connectors_enhancement"
down_revision: str | None = "0009_usage_quota_enhancement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB() if is_pg else sa.JSON()
    json_list_default = sa.text("'[]'::jsonb") if is_pg else sa.text("'[]'")
    json_obj_default = sa.text("'{}'::jsonb") if is_pg else sa.text("'{}'")

    op.add_column(
        "mcp_servers",
        sa.Column("category", sa.String(40), nullable=False, server_default="general"),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("auth_type", sa.String(30), nullable=False, server_default="none"),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("tool_prefix", sa.String(40), nullable=False, server_default=""),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("disabled_tools", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("cached_resources", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("cached_prompts", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("server_info", json_type, nullable=False, server_default=json_obj_default),
    )
    op.add_column(
        "mcp_servers",
        sa.Column("tags", json_type, nullable=False, server_default=json_list_default),
    )


def downgrade() -> None:
    op.drop_column("mcp_servers", "tags")
    op.drop_column("mcp_servers", "server_info")
    op.drop_column("mcp_servers", "cached_prompts")
    op.drop_column("mcp_servers", "cached_resources")
    op.drop_column("mcp_servers", "disabled_tools")
    op.drop_column("mcp_servers", "tool_prefix")
    op.drop_column("mcp_servers", "auth_type")
    op.drop_column("mcp_servers", "category")
