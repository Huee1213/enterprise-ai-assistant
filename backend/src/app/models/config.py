"""System runtime configuration and MCP server ORM models."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, JSONBType


def _utcnow() -> datetime:
    return datetime.now(UTC)


class SystemConfig(Base):
    __tablename__ = "system_configs"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONBType, default=dict, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )


class McpServer(Base):
    __tablename__ = "mcp_servers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    transport: Mapped[str] = mapped_column(
        String(30), nullable=False, default="streamable_http"
    )  # streamable_http | sse
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    headers_encrypted: Mapped[str] = mapped_column(Text, default="", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    require_approval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    category: Mapped[str] = mapped_column(String(40), default="general", nullable=False)
    auth_type: Mapped[str] = mapped_column(String(30), default="none", nullable=False)
    tool_prefix: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    hitl_tools: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    disabled_tools: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    cached_tools: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    cached_resources: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    cached_prompts: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    server_info: Mapped[dict] = mapped_column(JSONBType, default=dict, nullable=False)
    tags: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    last_status: Mapped[str] = mapped_column(String(30), default="unknown", nullable=False)
    last_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )
