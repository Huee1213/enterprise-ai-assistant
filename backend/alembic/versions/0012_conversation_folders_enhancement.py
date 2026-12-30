"""Enhance conversation_folders and conversations tables for Project-lite grouping.

Revision ID: 0012_folders_enhancement
Revises: 0011_kb_storage_enhancement
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012_folders_enhancement"
down_revision: str | None = "0011_kb_storage_enhancement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB() if is_pg else sa.JSON()
    json_list_default = sa.text("'[]'::jsonb") if is_pg else sa.text("'[]'")

    # ── conversation_folders ──────────────────────────────────────────────
    op.add_column(
        "conversation_folders",
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "conversation_folders",
        sa.Column("icon", sa.String(40), nullable=False, server_default="folder"),
    )
    op.add_column(
        "conversation_folders",
        sa.Column("color", sa.String(24), nullable=False, server_default="neutral"),
    )
    op.add_column(
        "conversation_folders",
        sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "conversation_folders",
        sa.Column("default_mode", sa.String(20), nullable=True),
    )
    op.add_column(
        "conversation_folders",
        sa.Column("default_kb_ids", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "conversation_folders",
        sa.Column("system_prompt", sa.Text(), nullable=False, server_default=""),
    )
    op.create_index("ix_conversation_folders_is_pinned", "conversation_folders", ["is_pinned"])

    # ── conversations ─────────────────────────────────────────────────────
    op.add_column(
        "conversations",
        sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "conversations",
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "conversations",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_conversations_is_pinned", "conversations", ["is_pinned"])
    op.create_index("ix_conversations_is_archived", "conversations", ["is_archived"])


def downgrade() -> None:
    op.drop_index("ix_conversations_is_archived", table_name="conversations")
    op.drop_index("ix_conversations_is_pinned", table_name="conversations")
    op.drop_column("conversations", "archived_at")
    op.drop_column("conversations", "is_archived")
    op.drop_column("conversations", "is_pinned")

    op.drop_index("ix_conversation_folders_is_pinned", table_name="conversation_folders")
    op.drop_column("conversation_folders", "system_prompt")
    op.drop_column("conversation_folders", "default_kb_ids")
    op.drop_column("conversation_folders", "default_mode")
    op.drop_column("conversation_folders", "is_pinned")
    op.drop_column("conversation_folders", "color")
    op.drop_column("conversation_folders", "icon")
    op.drop_column("conversation_folders", "description")
