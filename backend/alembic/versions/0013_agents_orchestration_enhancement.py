"""Enhance agent_profiles with orchestration, ACL, versioning, and cross-table links.

Revision ID: 0013_agents_enhancement
Revises: 0012_folders_enhancement
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_agents_enhancement"
down_revision: str | None = "0012_folders_enhancement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB() if is_pg else sa.JSON()
    json_list_default = sa.text("'[]'::jsonb") if is_pg else sa.text("'[]'")
    json_dict_default = sa.text("'{}'::jsonb") if is_pg else sa.text("'{}'")

    # ── agent_profiles ────────────────────────────────────────────────────
    op.add_column(
        "agent_profiles",
        sa.Column("icon", sa.String(40), nullable=False, server_default="bot"),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("color", sa.String(24), nullable=False, server_default="neutral"),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("category", sa.String(60), nullable=False, server_default="通用助手"),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("tags", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "agent_profiles",
        sa.Column(
            "allowed_departments", json_type, nullable=False, server_default=json_list_default
        ),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("max_tokens", sa.Integer(), nullable=True),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("score_threshold", sa.Float(), nullable=False, server_default="0"),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("welcome_message", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("starter_prompts", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("strict_citation", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "agent_profiles",
        sa.Column(
            "prompt_template_id",
            sa.String(36),
            *([sa.ForeignKey("prompt_templates.id", ondelete="SET NULL")] if is_pg else []),
            nullable=True,
        ),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "agent_profiles",
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── agent_versions ────────────────────────────────────────────────────
    op.create_table(
        "agent_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "agent_id",
            sa.String(36),
            sa.ForeignKey("agent_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="published"),
        sa.Column("author_id", sa.String(36), nullable=True),
        sa.Column("author_name", sa.String(100), nullable=False, server_default=""),
        sa.Column("note", sa.String(240), nullable=False, server_default=""),
        sa.Column("snapshot", json_type, nullable=False, server_default=json_dict_default),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_agent_versions_agent_id", "agent_versions", ["agent_id"])

    # ── Cross-table agent_id links ────────────────────────────────────────
    op.add_column(
        "conversations",
        sa.Column(
            "agent_id",
            sa.String(36),
            *([sa.ForeignKey("agent_profiles.id", ondelete="SET NULL")] if is_pg else []),
            nullable=True,
        ),
    )
    op.create_index("ix_conversations_agent_id", "conversations", ["agent_id"])

    op.add_column(
        "conversation_folders",
        sa.Column(
            "default_agent_id",
            sa.String(36),
            *([sa.ForeignKey("agent_profiles.id", ondelete="SET NULL")] if is_pg else []),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_conversation_folders_default_agent_id", "conversation_folders", ["default_agent_id"]
    )

    op.add_column(
        "llm_usage_logs",
        sa.Column("agent_id", sa.String(36), nullable=True),
    )
    op.create_index("ix_llm_usage_logs_agent_id", "llm_usage_logs", ["agent_id"])


def downgrade() -> None:
    op.drop_index("ix_llm_usage_logs_agent_id", table_name="llm_usage_logs")
    op.drop_column("llm_usage_logs", "agent_id")

    op.drop_index("ix_conversation_folders_default_agent_id", table_name="conversation_folders")
    op.drop_column("conversation_folders", "default_agent_id")

    op.drop_index("ix_conversations_agent_id", table_name="conversations")
    op.drop_column("conversations", "agent_id")

    op.drop_index("ix_agent_versions_agent_id", table_name="agent_versions")
    op.drop_table("agent_versions")

    op.drop_column("agent_profiles", "published_at")
    op.drop_column("agent_profiles", "current_version")
    op.drop_column("agent_profiles", "prompt_template_id")
    op.drop_column("agent_profiles", "strict_citation")
    op.drop_column("agent_profiles", "starter_prompts")
    op.drop_column("agent_profiles", "welcome_message")
    op.drop_column("agent_profiles", "score_threshold")
    op.drop_column("agent_profiles", "max_tokens")
    op.drop_column("agent_profiles", "allowed_departments")
    op.drop_column("agent_profiles", "tags")
    op.drop_column("agent_profiles", "category")
    op.drop_column("agent_profiles", "color")
    op.drop_column("agent_profiles", "icon")
