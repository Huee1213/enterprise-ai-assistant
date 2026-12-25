"""Add folders, artifacts, prompts, agent profiles, api keys, background jobs, and evaluations.

Revision ID: 0002_platform_prompts_evals
Revises: 0001_initial_schema
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_platform_prompts_evals"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB() if is_pg else sa.JSON()

    op.create_table(
        "conversation_folders",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_conversation_folders_user_id", "conversation_folders", ["user_id"])

    with op.batch_alter_table("conversations") as batch_op:
        batch_op.add_column(sa.Column("folder_id", sa.String(36), nullable=True))
        batch_op.add_column(sa.Column("prompt_id", sa.String(36), nullable=True))
        batch_op.add_column(sa.Column("prompt_version", sa.Integer(), nullable=True))
        batch_op.create_index("ix_conversations_folder_id", ["folder_id"])
        batch_op.create_foreign_key(
            "fk_conversations_folder_id",
            "conversation_folders",
            ["folder_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_table(
        "artifacts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            sa.String(36),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("content_html", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_markdown", sa.Text(), nullable=False, server_default=""),
        sa.Column("active_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("kb_saved_doc_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_artifacts_user_id", "artifacts", ["user_id"])
    op.create_index("ix_artifacts_conversation_id", "artifacts", ["conversation_id"])

    op.create_table(
        "artifact_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "artifact_id",
            sa.String(36),
            sa.ForeignKey("artifacts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(120), nullable=False, server_default=""),
        sa.Column("author", sa.String(100), nullable=False, server_default=""),
        sa.Column("content_html", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_markdown", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_artifact_versions_artifact_id", "artifact_versions", ["artifact_id"])

    op.create_table(
        "prompt_templates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("category", sa.String(60), nullable=False, server_default="自定义"),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "owner_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("author_name", sa.String(100), nullable=False, server_default=""),
        sa.Column("visibility", sa.String(20), nullable=False, server_default="workspace"),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("system_message", sa.Text(), nullable=False, server_default=""),
        sa.Column("variables", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("variable_values", json_type, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("model_config", json_type, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("tools", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_prompt_templates_name", "prompt_templates", ["name"])
    op.create_index("ix_prompt_templates_owner_id", "prompt_templates", ["owner_id"])
    op.create_index("ix_prompt_templates_status", "prompt_templates", ["status"])

    op.create_table(
        "prompt_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "prompt_id",
            sa.String(36),
            sa.ForeignKey("prompt_templates.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="published"),
        sa.Column("author_name", sa.String(100), nullable=False, server_default=""),
        sa.Column("note", sa.String(240), nullable=False, server_default=""),
        sa.Column("system_message", sa.Text(), nullable=False, server_default=""),
        sa.Column("variables", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("model_config", json_type, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("tools", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_prompt_versions_prompt_id", "prompt_versions", ["prompt_id"])

    op.create_table(
        "agent_profiles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("role_label", sa.String(80), nullable=False, server_default="Custom"),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("model", sa.String(120), nullable=False, server_default="gpt-4.1"),
        sa.Column("temperature", sa.Float(), nullable=False, server_default="0.4"),
        sa.Column("max_rounds", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("retrieval_mode", sa.String(20), nullable=False, server_default="hybrid"),
        sa.Column("top_k", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("rrf_k", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("use_rerank", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("system_prompt", sa.Text(), nullable=False, server_default=""),
        sa.Column("kb_ids", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("mcp_ids", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("require_hitl", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_by",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_agent_profiles_name", "agent_profiles", ["name"])

    op.create_table(
        "api_keys",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_by_name", sa.String(100), nullable=False, server_default=""),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("key_prefix", sa.String(40), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("scopes", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("rate_limit_rpm", sa.Integer(), nullable=False, server_default="120"),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_api_keys_user_id", "api_keys", ["user_id"])
    op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"])
    op.create_index("ix_api_keys_status", "api_keys", ["status"])

    op.create_table(
        "background_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("job_type", sa.String(40), nullable=False),
        sa.Column("name", sa.String(240), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("target_id", sa.String(64), nullable=False, server_default=""),
        sa.Column("triggered_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("logs", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("error_message", sa.Text(), nullable=False, server_default=""),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_background_jobs_job_type", "background_jobs", ["job_type"])
    op.create_index("ix_background_jobs_status", "background_jobs", ["status"])
    op.create_index("ix_background_jobs_target_id", "background_jobs", ["target_id"])
    op.create_index("ix_background_jobs_created_at", "background_jobs", ["created_at"])

    op.create_table(
        "eval_datasets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("cases", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("created_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_eval_datasets_name", "eval_datasets", ["name"])

    op.create_table(
        "eval_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column(
            "dataset_id",
            sa.String(36),
            sa.ForeignKey("eval_datasets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("dataset_name", sa.String(160), nullable=False, server_default=""),
        sa.Column("baseline_label", sa.String(120), nullable=False, server_default="Baseline"),
        sa.Column("candidate_label", sa.String(120), nullable=False, server_default="Candidate"),
        sa.Column("baseline_prompt_id", sa.String(36), nullable=True),
        sa.Column("candidate_prompt_id", sa.String(36), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="completed"),
        sa.Column("pass_rate_a", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pass_rate_b", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("avg_latency_a", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("avg_latency_b", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metrics", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("cases", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("created_by", sa.String(100), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_eval_runs_dataset_id", "eval_runs", ["dataset_id"])
    op.create_index("ix_eval_runs_status", "eval_runs", ["status"])
    op.create_index("ix_eval_runs_created_at", "eval_runs", ["created_at"])

    with op.batch_alter_table("llm_usage_logs") as batch_op:
        batch_op.add_column(sa.Column("prompt_id", sa.String(36), nullable=True))
        batch_op.add_column(sa.Column("api_key_id", sa.String(36), nullable=True))
        batch_op.add_column(
            sa.Column("cost_usd_micros", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("query_preview", sa.String(300), nullable=False, server_default="")
        )
        batch_op.add_column(
            sa.Column("trace_detail", json_type, nullable=False, server_default=sa.text("'{}'"))
        )
        batch_op.create_index("ix_llm_usage_logs_prompt_id", ["prompt_id"])
        batch_op.create_index("ix_llm_usage_logs_api_key_id", ["api_key_id"])


def downgrade() -> None:
    with op.batch_alter_table("llm_usage_logs") as batch_op:
        batch_op.drop_index("ix_llm_usage_logs_api_key_id")
        batch_op.drop_index("ix_llm_usage_logs_prompt_id")
        batch_op.drop_column("trace_detail")
        batch_op.drop_column("query_preview")
        batch_op.drop_column("cost_usd_micros")
        batch_op.drop_column("api_key_id")
        batch_op.drop_column("prompt_id")

    for table in (
        "eval_runs",
        "eval_datasets",
        "background_jobs",
        "api_keys",
        "agent_profiles",
        "prompt_versions",
        "prompt_templates",
        "artifact_versions",
        "artifacts",
    ):
        op.drop_table(table)

    with op.batch_alter_table("conversations") as batch_op:
        batch_op.drop_constraint("fk_conversations_folder_id", type_="foreignkey")
        batch_op.drop_index("ix_conversations_folder_id")
        batch_op.drop_column("prompt_version")
        batch_op.drop_column("prompt_id")
        batch_op.drop_column("folder_id")

    op.drop_table("conversation_folders")
