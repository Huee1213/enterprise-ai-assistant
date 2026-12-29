"""Enhance api_keys table with governance, IP/KB/model ACLs, quota, and rotation metadata.

Revision ID: 0007_api_keys_enhancement
Revises: 0006_jobs_enhancement
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_api_keys_enhancement"
down_revision: str | None = "0006_jobs_enhancement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB() if is_pg else sa.JSON()
    json_list_default = sa.text("'[]'::jsonb") if is_pg else sa.text("'[]'")

    op.add_column(
        "api_keys",
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "api_keys",
        sa.Column("owner_type", sa.String(20), nullable=False, server_default="workspace"),
    )
    op.add_column(
        "api_keys",
        sa.Column("monthly_token_quota", sa.Integer(), nullable=True),
    )
    op.add_column(
        "api_keys",
        sa.Column("allowed_ips", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "api_keys",
        sa.Column("allowed_kb_ids", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "api_keys",
        sa.Column("allowed_models", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "api_keys",
        sa.Column("last_used_ip", sa.String(64), nullable=False, server_default=""),
    )
    op.add_column(
        "api_keys",
        sa.Column("request_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "api_keys",
        sa.Column("rotated_from_id", sa.String(36), nullable=True),
    )
    op.add_column(
        "api_keys",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=True,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_api_keys_owner_type", "api_keys", ["owner_type"])
    op.create_index("ix_api_keys_rotated_from_id", "api_keys", ["rotated_from_id"])


def downgrade() -> None:
    op.drop_index("ix_api_keys_rotated_from_id", table_name="api_keys")
    op.drop_index("ix_api_keys_owner_type", table_name="api_keys")
    op.drop_column("api_keys", "updated_at")
    op.drop_column("api_keys", "rotated_from_id")
    op.drop_column("api_keys", "request_count")
    op.drop_column("api_keys", "last_used_ip")
    op.drop_column("api_keys", "allowed_models")
    op.drop_column("api_keys", "allowed_kb_ids")
    op.drop_column("api_keys", "allowed_ips")
    op.drop_column("api_keys", "monthly_token_quota")
    op.drop_column("api_keys", "owner_type")
    op.drop_column("api_keys", "description")
