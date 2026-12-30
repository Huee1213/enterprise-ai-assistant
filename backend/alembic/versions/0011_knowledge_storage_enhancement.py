"""Enhance knowledge_bases, documents, and document_chunks tables for full storage & ACL governance.

Revision ID: 0011_kb_storage_enhancement
Revises: 0010_mcp_connectors_enhancement
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_kb_storage_enhancement"
down_revision: str | None = "0010_mcp_connectors_enhancement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB() if is_pg else sa.JSON()
    json_list_default = sa.text("'[]'::jsonb") if is_pg else sa.text("'[]'")

    # ── knowledge_bases ───────────────────────────────────────────────────
    op.add_column(
        "knowledge_bases",
        sa.Column("allowed_departments", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "knowledge_bases",
        sa.Column("chunk_strategy", sa.String(30), nullable=False, server_default="smart_markdown"),
    )
    op.add_column(
        "knowledge_bases",
        sa.Column("custom_separator", sa.String(64), nullable=False, server_default=""),
    )
    op.add_column(
        "knowledge_bases",
        sa.Column("storage_quota_mb", sa.Integer(), nullable=True),
    )
    op.add_column(
        "knowledge_bases",
        sa.Column("tags", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "knowledge_bases",
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_knowledge_bases_is_archived", "knowledge_bases", ["is_archived"])

    # ── documents ─────────────────────────────────────────────────────────
    op.add_column(
        "documents",
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "documents",
        sa.Column("source_type", sa.String(20), nullable=False, server_default="upload"),
    )
    op.add_column(
        "documents",
        sa.Column("tags", json_type, nullable=False, server_default=json_list_default),
    )
    op.add_column(
        "documents",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "documents",
        sa.Column("char_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "documents",
        sa.Column("token_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "documents",
        sa.Column("embedding_model", sa.String(200), nullable=False, server_default=""),
    )
    op.add_column(
        "documents",
        sa.Column("embedding_dim", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "documents",
        sa.Column("last_indexed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_documents_is_enabled", "documents", ["is_enabled"])
    op.create_index("idx_documents_kb_hash", "documents", ["kb_id", "file_hash"])

    # ── document_chunks ───────────────────────────────────────────────────
    op.add_column(
        "document_chunks",
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "document_chunks",
        sa.Column("is_edited", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "document_chunks",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    op.drop_column("document_chunks", "updated_at")
    op.drop_column("document_chunks", "is_edited")
    op.drop_column("document_chunks", "is_enabled")

    op.drop_index("idx_documents_kb_hash", table_name="documents")
    op.drop_index("ix_documents_is_enabled", table_name="documents")
    op.drop_column("documents", "last_indexed_at")
    op.drop_column("documents", "embedding_dim")
    op.drop_column("documents", "embedding_model")
    op.drop_column("documents", "token_count")
    op.drop_column("documents", "char_count")
    op.drop_column("documents", "version")
    op.drop_column("documents", "tags")
    op.drop_column("documents", "source_type")
    op.drop_column("documents", "is_enabled")

    op.drop_index("ix_knowledge_bases_is_archived", table_name="knowledge_bases")
    op.drop_column("knowledge_bases", "is_archived")
    op.drop_column("knowledge_bases", "tags")
    op.drop_column("knowledge_bases", "storage_quota_mb")
    op.drop_column("knowledge_bases", "custom_separator")
    op.drop_column("knowledge_bases", "chunk_strategy")
    op.drop_column("knowledge_bases", "allowed_departments")
