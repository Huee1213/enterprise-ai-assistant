"""Enhance conversations and messages for runtime overrides, forks, variants, feedback, and HITL persistence.

Revision ID: 0015_chat_qa_enhancement
Revises: 0014_prompts_enhancement
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015_chat_qa_enhancement"
down_revision: str | None = "0014_prompts_enhancement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB() if is_pg else sa.JSON()
    json_list_default = sa.text("'[]'::jsonb") if is_pg else sa.text("'[]'")
    json_dict_default = sa.text("'{}'::jsonb") if is_pg else sa.text("'{}'")

    # ── conversations ────────────────────────────────────────────────────
    op.add_column(
        "conversations",
        sa.Column("runtime_config", json_type, nullable=False, server_default=json_dict_default),
    )
    op.add_column(
        "conversations",
        sa.Column("forked_from_conversation_id", sa.String(36), nullable=True),
    )
    op.create_index(
        "ix_conversations_forked_from_conversation_id",
        "conversations",
        ["forked_from_conversation_id"],
    )
    op.add_column(
        "conversations",
        sa.Column("forked_from_message_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "conversations",
        sa.Column("checkpoint_epoch", sa.Integer(), nullable=False, server_default="0"),
    )

    # ── messages ─────────────────────────────────────────────────────────
    op.add_column(
        "messages",
        sa.Column("agent_id", sa.String(36), nullable=True),
    )
    op.create_index("ix_messages_agent_id", "messages", ["agent_id"])
    op.add_column(
        "messages",
        sa.Column("agent_name", sa.String(120), nullable=False, server_default=""),
    )
    op.add_column(
        "messages",
        sa.Column("trace_id", sa.String(40), nullable=True),
    )
    op.create_index("ix_messages_trace_id", "messages", ["trace_id"])
    op.add_column(
        "messages",
        sa.Column("status", sa.String(20), nullable=False, server_default="done"),
    )
    op.add_column(
        "messages",
        sa.Column("pending_approval", json_type, nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("feedback", json_type, nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("variants", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "messages",
        sa.Column("active_variant_index", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "messages",
        sa.Column("followups", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "messages",
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("messages", "edited_at")
    op.drop_column("messages", "followups")
    op.drop_column("messages", "active_variant_index")
    op.drop_column("messages", "variants")
    op.drop_column("messages", "feedback")
    op.drop_column("messages", "pending_approval")
    op.drop_column("messages", "status")
    op.drop_index("ix_messages_trace_id", table_name="messages")
    op.drop_column("messages", "trace_id")
    op.drop_column("messages", "agent_name")
    op.drop_index("ix_messages_agent_id", table_name="messages")
    op.drop_column("messages", "agent_id")

    op.drop_column("conversations", "checkpoint_epoch")
    op.drop_column("conversations", "forked_from_message_id")
    op.drop_index(
        "ix_conversations_forked_from_conversation_id",
        table_name="conversations",
    )
    op.drop_column("conversations", "forked_from_conversation_id")
    op.drop_column("conversations", "runtime_config")
