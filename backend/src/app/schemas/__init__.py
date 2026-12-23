"""Pydantic v2 API schemas for all domains."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

# ── Common ────────────────────────────────────────────────────────────────


class ServiceStatus(BaseModel):
    name: str
    status: str  # connected | disconnected | configured | not configured | alive | offline | ready | not_ready
    info: str = ""


class HealthStatus(BaseModel):
    status: str  # healthy | degraded
    version: str
    server_time: str
    uptime_seconds: float
    services: list[ServiceStatus]
    db_connected: bool = False
    pgvector_enabled: bool = False
    redis_connected: bool = False
    worker_alive: bool = False
    llm_configured: bool = False
    embedding_ready: bool = False


# ── Auth & Users ──────────────────────────────────────────────────────────


class UserPublic(BaseModel):
    id: str
    username: str
    role: str
    display_name: str
    created_at: str
    employee_id: str | None = None
    avatar_url: str = ""
    phone: str = ""
    is_active: bool = True
    is_online: bool = False
    is_super_admin: bool = False
    permissions: list[str] = Field(default_factory=list)


class LoginRequest(BaseModel):
    username: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPublic


class RegisterUserRequest(BaseModel):
    username: str
    password: str
    display_name: str = ""
    employee_id: str | None = None
    phone: str = ""
    role: str = "employee"
    permissions: list[str] = Field(default_factory=list)


class UpdateProfileRequest(BaseModel):
    display_name: str | None = None
    password: str | None = None
    avatar_url: str | None = None
    phone: str | None = None


class UpdateUserRequest(BaseModel):
    display_name: str | None = None
    password: str | None = None
    employee_id: str | None = None
    avatar_url: str | None = None
    phone: str | None = None
    is_active: bool | None = None


class UpdateAdminPermissionsRequest(BaseModel):
    permissions: list[str] = Field(default_factory=list)


class CheckEmployeeIdsRequest(BaseModel):
    employee_ids: list[str] = Field(default_factory=list)


class BatchDeleteUsersRequest(BaseModel):
    user_ids: list[str] = Field(default_factory=list)


class BatchImportUsersRequest(BaseModel):
    users: list[dict[str, Any]] = Field(default_factory=list)
    default_password: str = "Emp@123456"


class PreferencesRequest(BaseModel):
    preferences: dict[str, Any] = Field(default_factory=dict)


# ── Knowledge Bases & Documents ───────────────────────────────────────────


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = ""
    visibility: str = "public"  # public | restricted
    chunk_size: int = Field(default=1000, ge=100, le=8000)
    chunk_overlap: int = Field(default=200, ge=0, le=2000)


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    visibility: str | None = None
    chunk_size: int | None = Field(default=None, ge=100, le=8000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=2000)


class KnowledgeBaseOut(BaseModel):
    id: str
    name: str
    description: str
    visibility: str
    chunk_size: int
    chunk_overlap: int
    embedding_model: str
    doc_count: int = 0
    chunk_count: int = 0
    created_by: str | None = None
    created_at: str
    updated_at: str


class KBMemberEntry(BaseModel):
    user_id: str
    role: str = "viewer"  # viewer | editor | owner


class KBMemberOut(BaseModel):
    user_id: str
    username: str
    display_name: str
    role: str


class KBMemberUpdateRequest(BaseModel):
    members: list[KBMemberEntry] = Field(default_factory=list)


class DocumentOut(BaseModel):
    id: str
    kb_id: str
    kb_name: str = ""
    filename: str
    content_type: str
    size: int
    status: str
    progress: int
    error_message: str = ""
    chunk_count: int
    uploaded_at: str
    updated_at: str


class ChunkOut(BaseModel):
    index: int
    content: str
    token_count: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentDetailOut(DocumentOut):
    original_content: str = ""
    chunks: list[ChunkOut] = Field(default_factory=list)


class BatchDeleteDocsRequest(BaseModel):
    ids: list[str] = Field(default_factory=list)


class RetrieveTestRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    kb_ids: list[str] = Field(default_factory=list)
    mode: str | None = None  # hybrid | vector | keyword
    top_k: int | None = Field(default=None, ge=1, le=50)
    use_rerank: bool = True


class RetrievalHit(BaseModel):
    kb_id: str
    kb_name: str
    doc_id: str
    source: str
    chunk_index: int
    content: str
    score: float
    vec_score: float = 0.0
    lex_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float | None = None
    match_type: str = "hybrid"


# ── Chat & Memory ─────────────────────────────────────────────────────────


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=16000)
    conversation_id: str | None = None
    mode: str = "agent"  # agent | rag
    kb_ids: list[str] = Field(default_factory=list)


class ResumeChatRequest(BaseModel):
    approved: bool
    reason: str = ""


class TitleRequest(BaseModel):
    message: str


class SaveTitleRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class BulkDeleteConvsRequest(BaseModel):
    conversation_ids: list[str] = Field(default_factory=list)


class BulkDeleteMsgsRequest(BaseModel):
    message_ids: list[int] = Field(default_factory=list)


class BulkDeleteIdsRequest(BaseModel):
    ids: list[int] = Field(default_factory=list)


# ── Config & MCP ──────────────────────────────────────────────────────────


class ConfigUpdateRequest(BaseModel):
    config: dict[str, Any] = Field(default_factory=dict)


class FetchModelsRequest(BaseModel):
    provider: str = "openai"
    api_key: str = ""
    api_base: str = ""


class EmbeddingModelActionRequest(BaseModel):
    model: str
    download_provider: str | None = None


class McpServerCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = ""
    transport: str = "streamable_http"  # streamable_http | sse
    url: str = Field(..., min_length=1, max_length=500)
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True
    require_approval: bool = False
    timeout_seconds: int = Field(default=30, ge=5, le=180)


class McpServerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    transport: str | None = None
    url: str | None = Field(default=None, min_length=1, max_length=500)
    headers: dict[str, str] | None = None
    enabled: bool | None = None
    require_approval: bool | None = None
    timeout_seconds: int | None = Field(default=None, ge=5, le=180)


class McpServerOut(BaseModel):
    id: str
    name: str
    description: str
    transport: str
    url: str
    headers_masked: dict[str, str] = Field(default_factory=dict)
    enabled: bool
    require_approval: bool
    timeout_seconds: int
    cached_tools: list[dict[str, Any]] = Field(default_factory=list)
    last_status: str
    last_error: str = ""
    last_checked_at: str | None = None
    created_at: str
    updated_at: str
