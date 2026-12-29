"""Add request_id and response_preview columns to llm_usage_logs and index request_id on audit_logs.

Revision ID: 0008_logs_trace_enhancement
Revises: 0007_api_keys_enhancement
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_logs_trace_enhancement"
down_revision: str | None = "0007_api_keys_enhancement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "llm_usage_logs",
        sa.Column("request_id", sa.String(64), nullable=False, server_default=""),
    )
    op.add_column(
        "llm_usage_logs",
        sa.Column("response_preview", sa.Text(), nullable=False, server_default=""),
    )
    op.create_index("ix_llm_usage_logs_request_id", "llm_usage_logs", ["request_id"])
    op.create_index("ix_audit_logs_request_id", "audit_logs", ["request_id"])


def downgrade() -> None:
    op.drop_index("ix_audit_logs_request_id", table_name="audit_logs")
    op.drop_index("ix_llm_usage_logs_request_id", table_name="llm_usage_logs")
    op.drop_column("llm_usage_logs", "response_preview")
    op.drop_column("llm_usage_logs", "request_id")
