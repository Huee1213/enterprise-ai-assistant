"""Enhance prompt_templates and prompt_versions for workbench governance, schema, and test cases.

Revision ID: 0014_prompts_enhancement
Revises: 0013_agents_enhancement
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014_prompts_enhancement"
down_revision: str | None = "0013_agents_enhancement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB() if is_pg else sa.JSON()
    json_list_default = sa.text("'[]'::jsonb") if is_pg else sa.text("'[]'")
    json_dict_default = sa.text("'{}'::jsonb") if is_pg else sa.text("'{}'")

    # ── prompt_templates ──────────────────────────────────────────────────
    op.add_column(
        "prompt_templates",
        sa.Column("tags", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "prompt_templates",
        sa.Column(
            "allowed_departments", json_type, nullable=False, server_default=json_list_default
        ),
    )
    op.add_column(
        "prompt_templates",
        sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "prompt_templates",
        sa.Column("user_template", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "prompt_templates",
        sa.Column("variable_schema", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "prompt_templates",
        sa.Column("default_kb_ids", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "prompt_templates",
        sa.Column("test_cases", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "prompt_templates",
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── prompt_versions ───────────────────────────────────────────────────
    op.add_column(
        "prompt_versions",
        sa.Column("author_id", sa.String(36), nullable=True),
    )
    op.add_column(
        "prompt_versions",
        sa.Column("version_tag", sa.String(40), nullable=False, server_default=""),
    )
    op.add_column(
        "prompt_versions",
        sa.Column("user_template", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "prompt_versions",
        sa.Column("variable_schema", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "prompt_versions",
        sa.Column("variable_values", json_type, nullable=False, server_default=json_dict_default),
    )
    op.add_column(
        "prompt_versions",
        sa.Column("default_kb_ids", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "prompt_versions",
        sa.Column("tags", json_type, nullable=False, server_default=json_list_default),
    )


def downgrade() -> None:
    op.drop_column("prompt_versions", "tags")
    op.drop_column("prompt_versions", "default_kb_ids")
    op.drop_column("prompt_versions", "variable_values")
    op.drop_column("prompt_versions", "variable_schema")
    op.drop_column("prompt_versions", "user_template")
    op.drop_column("prompt_versions", "version_tag")
    op.drop_column("prompt_versions", "author_id")

    op.drop_column("prompt_templates", "published_at")
    op.drop_column("prompt_templates", "test_cases")
    op.drop_column("prompt_templates", "default_kb_ids")
    op.drop_column("prompt_templates", "variable_schema")
    op.drop_column("prompt_templates", "user_template")
    op.drop_column("prompt_templates", "is_pinned")
    op.drop_column("prompt_templates", "allowed_departments")
    op.drop_column("prompt_templates", "tags")
