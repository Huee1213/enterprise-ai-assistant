"""Add email, title, bio, and password_updated_at columns to users.

Revision ID: 0016_user_profile_enhancement
Revises: 0015_chat_qa_enhancement
Create Date: 2027-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_user_profile_enhancement"
down_revision: str | None = "0015_chat_qa_enhancement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("email", sa.String(160), nullable=False, server_default=""),
    )
    op.create_index("ix_users_email", "users", ["email"])
    op.add_column(
        "users",
        sa.Column("title", sa.String(100), nullable=False, server_default=""),
    )
    op.add_column(
        "users",
        sa.Column("bio", sa.String(500), nullable=False, server_default=""),
    )
    op.add_column(
        "users",
        sa.Column("password_updated_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "password_updated_at")
    op.drop_column("users", "bio")
    op.drop_column("users", "title")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_column("users", "email")
