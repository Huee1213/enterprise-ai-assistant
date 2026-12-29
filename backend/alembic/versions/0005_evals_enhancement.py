"""Enhance eval_datasets and eval_runs tables for full enterprise evaluation lifecycle.

Revision ID: 0005_evals_enhancement
Revises: 0004_user_quota_columns
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_evals_enhancement"
down_revision: str | None = "0004_user_quota_columns"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB() if is_pg else sa.JSON()
    json_list_default = sa.text("'[]'::jsonb") if is_pg else sa.text("'[]'")
    json_obj_default = sa.text("'{}'::jsonb") if is_pg else sa.text("'{}'")

    # eval_datasets enhancements
    op.add_column(
        "eval_datasets",
        sa.Column("tags", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "eval_datasets",
        sa.Column("default_kb_ids", json_type, nullable=False, server_default=json_list_default),
    )

    # eval_runs enhancements
    op.add_column(
        "eval_runs",
        sa.Column("baseline_config", json_type, nullable=False, server_default=json_obj_default),
    )
    op.add_column(
        "eval_runs",
        sa.Column("candidate_config", json_type, nullable=False, server_default=json_obj_default),
    )
    op.add_column(
        "eval_runs",
        sa.Column("judge_config", json_type, nullable=False, server_default=json_obj_default),
    )
    op.add_column(
        "eval_runs",
        sa.Column("execution_mode", sa.String(20), nullable=False, server_default="live"),
    )
    op.add_column(
        "eval_runs",
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "eval_runs",
        sa.Column("processed_cases", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "eval_runs",
        sa.Column("total_cases", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "eval_runs",
        sa.Column("avg_score_a", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "eval_runs",
        sa.Column("avg_score_b", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "eval_runs",
        sa.Column("summary", json_type, nullable=False, server_default=json_obj_default),
    )
    op.add_column(
        "eval_runs",
        sa.Column("error_message", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "eval_runs",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("eval_runs", "started_at")
    op.drop_column("eval_runs", "error_message")
    op.drop_column("eval_runs", "summary")
    op.drop_column("eval_runs", "avg_score_b")
    op.drop_column("eval_runs", "avg_score_a")
    op.drop_column("eval_runs", "total_cases")
    op.drop_column("eval_runs", "processed_cases")
    op.drop_column("eval_runs", "progress")
    op.drop_column("eval_runs", "execution_mode")
    op.drop_column("eval_runs", "judge_config")
    op.drop_column("eval_runs", "candidate_config")
    op.drop_column("eval_runs", "baseline_config")

    op.drop_column("eval_datasets", "default_kb_ids")
    op.drop_column("eval_datasets", "tags")
