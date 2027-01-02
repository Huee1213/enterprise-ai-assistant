"""Pydantic v2 API schemas for all domains."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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
    email: str = ""
    title: str = ""
    bio: str = ""
    department: str = "默认部门"
    tokens_30d: int = 0
    monthly_token_quota: int | None = None
    quota_enforce: bool = False
    password_updated_at: str | None = None
    last_login_at: str | None = None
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


class PublicLoginConfigOut(BaseModel):
    app_name: str
    app_version: str
    workspace_name: str
    sso_conflict_enabled: bool
    supported_identifiers: list[str] = Field(
        default_factory=lambda: ["username", "employee_id", "email"]
    )
    access_token_expire_minutes: int
    refresh_token_expire_days: int
    login_max_attempts: int
    login_lockout_seconds: int
    password_min_length: int = 8
    password_max_length: int = 128


class RegisterUserRequest(BaseModel):
    username: str
    password: str
    display_name: str = ""
    employee_id: str | None = None
    phone: str = ""
    email: str = ""
    title: str = ""
    bio: str = ""
    department: str = "默认部门"
    role: str = "employee"
    permissions: list[str] = Field(default_factory=list)
    monthly_token_quota: int | None = Field(default=None, ge=1_000, le=1_000_000_000)
    quota_enforce: bool = False


class UpdateProfileRequest(BaseModel):
    display_name: str | None = None
    email: str | None = None
    title: str | None = None
    bio: str | None = None
    avatar_url: str | None = None
    phone: str | None = None
    current_password: str | None = None
    password: str | None = None
    revoke_other_sessions: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=1)
    revoke_other_sessions: bool = True


class UpdateUserRequest(BaseModel):
    display_name: str | None = None
    password: str | None = None
    employee_id: str | None = None
    avatar_url: str | None = None
    phone: str | None = None
    email: str | None = None
    title: str | None = None
    bio: str | None = None
    department: str | None = None
    role: str | None = None
    is_active: bool | None = None
    monthly_token_quota: int | None = Field(default=None, ge=1_000, le=1_000_000_000)
    clear_monthly_token_quota: bool = False
    quota_enforce: bool | None = None


class UpdateAdminPermissionsRequest(BaseModel):
    permissions: list[str] = Field(default_factory=list)


class CheckEmployeeIdsRequest(BaseModel):
    employee_ids: list[str] = Field(default_factory=list)


class BatchDeleteUsersRequest(BaseModel):
    user_ids: list[str] = Field(default_factory=list)


class BatchUpdateUsersRequest(BaseModel):
    user_ids: list[str] = Field(default_factory=list)
    is_active: bool | None = None
    department: str | None = None
    monthly_token_quota: int | None = Field(default=None, ge=1_000, le=1_000_000_000)
    clear_monthly_token_quota: bool = False
    quota_enforce: bool | None = None


class UserKBMembershipOut(BaseModel):
    kb_id: str
    kb_name: str
    visibility: str
    role: str
    doc_count: int = 0


class BatchImportUsersRequest(BaseModel):
    users: list[dict[str, Any]] = Field(default_factory=list)
    default_password: str = "Emp@123456"


class PreferencesRequest(BaseModel):
    preferences: dict[str, Any] = Field(default_factory=dict)


# ── Knowledge Bases & Documents ───────────────────────────────────────────


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = ""
    visibility: str = "public"  # public | department | private | restricted
    allowed_departments: list[str] = Field(default_factory=list)
    chunk_size: int = Field(default=1000, ge=100, le=8000)
    chunk_overlap: int = Field(default=200, ge=0, le=2000)
    chunk_strategy: str = "smart_markdown"
    custom_separator: str = Field(default="", max_length=64)
    storage_quota_mb: int | None = Field(default=None, ge=1, le=102400)
    tags: list[str] = Field(default_factory=list)


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    visibility: str | None = None
    allowed_departments: list[str] | None = None
    chunk_size: int | None = Field(default=None, ge=100, le=8000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=2000)
    chunk_strategy: str | None = None
    custom_separator: str | None = Field(default=None, max_length=64)
    storage_quota_mb: int | None = Field(default=None, ge=0, le=102400)
    tags: list[str] | None = None
    is_archived: bool | None = None


class KnowledgeBaseOut(BaseModel):
    id: str
    name: str
    description: str
    visibility: str
    allowed_departments: list[str] = Field(default_factory=list)
    chunk_size: int
    chunk_overlap: int
    chunk_strategy: str = "smart_markdown"
    custom_separator: str = ""
    storage_quota_mb: int | None = None
    tags: list[str] = Field(default_factory=list)
    is_archived: bool = False
    embedding_model: str
    doc_count: int = 0
    ready_doc_count: int = 0
    processing_doc_count: int = 0
    failed_doc_count: int = 0
    disabled_doc_count: int = 0
    chunk_count: int = 0
    vectorized_chunk_count: int = 0
    vector_coverage_pct: float = 0.0
    storage_bytes: int = 0
    member_count: int = 0
    bound_agent_count: int = 0
    bound_api_key_count: int = 0
    bound_eval_dataset_count: int = 0
    index_health: str = "empty"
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
    department: str = "默认部门"
    role: str


class KBMemberUpdateRequest(BaseModel):
    members: list[KBMemberEntry] = Field(default_factory=list)


class KBReindexRequest(BaseModel):
    mode: str = Field(default="reembed", pattern="^(reembed|rechunk)$")
    preserve_manual_chunks: bool = True


class ChunkPreviewRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=200000)
    strategy: str = "smart_markdown"
    chunk_size: int = Field(default=1000, ge=100, le=8000)
    chunk_overlap: int = Field(default=200, ge=0, le=2000)
    custom_separator: str = Field(default="", max_length=64)
    is_markdown: bool = True


class TextDocumentCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=180)
    content: str = Field(..., min_length=1, max_length=2_000_000)
    format: str = Field(default="md", pattern="^(md|txt)$")
    tags: list[str] = Field(default_factory=list)


class DocumentUpdateRequest(BaseModel):
    filename: str | None = Field(default=None, min_length=1, max_length=255)
    is_enabled: bool | None = None
    tags: list[str] | None = None


class DocumentOut(BaseModel):
    id: str
    kb_id: str
    kb_name: str = ""
    filename: str
    content_type: str
    size: int
    file_hash: str = ""
    status: str
    progress: int
    error_message: str = ""
    chunk_count: int
    is_enabled: bool = True
    source_type: str = "upload"
    tags: list[str] = Field(default_factory=list)
    version: int = 1
    char_count: int = 0
    token_count: int = 0
    embedding_model: str = ""
    embedding_dim: int = 0
    last_indexed_at: str | None = None
    uploaded_by: str | None = None
    uploader_name: str = ""
    uploaded_at: str
    updated_at: str
    duplicate_action: str | None = None


class ChunkOut(BaseModel):
    id: str = ""
    index: int
    content: str
    token_count: int = 0
    char_count: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True
    is_edited: bool = False
    has_vector: bool = False
    embedding_dim: int = 0
    embedding_model: str = ""
    updated_at: str = ""


class ChunkCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=20000)
    metadata: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True


class ChunkUpdateRequest(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    metadata: dict[str, Any] | None = None
    is_enabled: bool | None = None


class DocumentDetailOut(DocumentOut):
    original_content: str = ""
    chunks: list[ChunkOut] = Field(default_factory=list)


class BatchDeleteDocsRequest(BaseModel):
    ids: list[str] = Field(default_factory=list)


class BatchDocActionRequest(BaseModel):
    ids: list[str] = Field(default_factory=list)
    action: str = Field(..., pattern="^(enable|disable|retry|delete|move)$")
    target_kb_id: str | None = None


class RetrieveTestRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    kb_ids: list[str] = Field(default_factory=list)
    doc_ids: list[str] = Field(default_factory=list)
    mode: str | None = None  # hybrid | vector | keyword
    top_k: int | None = Field(default=None, ge=1, le=50)
    use_rerank: bool = True
    score_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    rrf_vector_weight: float | None = Field(default=None, ge=0.0, le=5.0)
    rrf_keyword_weight: float | None = Field(default=None, ge=0.0, le=5.0)


class RetrieveToEvalRequest(BaseModel):
    dataset_id: str | None = None
    new_dataset_name: str = ""
    category: str = "召回回归"
    query: str = Field(..., min_length=1, max_length=2000)
    expected: str = ""
    context_hint: str = ""
    kb_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class RetrievalHit(BaseModel):
    chunk_id: str = ""
    kb_id: str
    kb_name: str
    doc_id: str
    source: str
    chunk_index: int
    token_count: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)
    content: str
    score: float
    vec_score: float = 0.0
    lex_score: float = 0.0
    vector_score: float = 0.0
    bm25_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float | None = None
    match_type: str = "hybrid"


# ── Chat & Memory ─────────────────────────────────────────────────────────


class ChatRuntimeConfig(BaseModel):
    model: str | None = Field(default=None, max_length=120)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=64, le=128000)
    enable_web_search: bool | None = None
    strict_citation: bool | None = None
    enable_memory: bool | None = None
    include_canvas_context: bool | None = None


class ChatRequest(BaseModel):
    message: str = Field(default="", max_length=16000)
    conversation_id: str | None = None
    mode: str = "agent"  # agent | rag
    kb_ids: list[str] = Field(default_factory=list)
    attachment_ids: list[str] = Field(default_factory=list)
    folder_id: str | None = None
    agent_id: str | None = None
    prompt_id: str | None = None
    prompt_variables: dict[str, str] | None = None
    runtime_overrides: dict[str, Any] | None = None
    canvas_artifact_id: str | None = None
    regenerate_message_id: int | None = None
    create_artifact: bool = False

    @model_validator(mode="after")
    def _ensure_message_or_attachments(self) -> ChatRequest:
        if not self.message.strip() and not self.attachment_ids and not self.regenerate_message_id:
            raise ValueError("消息内容和附件不能同时为空")
        return self


class CreateConversationRequest(BaseModel):
    folder_id: str | None = None
    agent_id: str | None = None
    prompt_id: str | None = None
    title: str = "新对话"
    mode: str | None = None
    kb_ids: list[str] | None = None
    runtime_config: dict[str, Any] | None = None
    create_artifact: bool = True


class ConversationUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    folder_id: str | None = None
    agent_id: str | None = None
    prompt_id: str | None = None
    is_pinned: bool | None = None
    is_archived: bool | None = None
    mode: str | None = None
    kb_ids: list[str] | None = None
    runtime_config: dict[str, Any] | None = None


class BulkConversationActionRequest(BaseModel):
    conversation_ids: list[str] = Field(..., min_length=1, max_length=200)
    action: Literal["move", "archive", "unarchive", "pin", "unpin", "delete"]
    folder_id: str | None = None


class ForkConversationRequest(BaseModel):
    up_to_message_id: int | None = None
    title: str | None = Field(default=None, max_length=200)
    copy_artifact: bool = False


class SwitchVariantRequest(BaseModel):
    variant_index: int = Field(..., ge=0)


class MessageFeedbackRequest(BaseModel):
    rating: Literal["up", "down"] | None = None
    reasons: list[str] = Field(default_factory=list)
    comment: str = Field(default="", max_length=500)


class MessageToEvalRequest(BaseModel):
    dataset_id: str | None = None
    new_dataset_name: str = ""
    category: str = ""
    query: str = ""
    expected: str = ""
    context_hint: str = ""
    kb_ids: list[str] | None = None
    tags: list[str] = Field(default_factory=list)


class UserMemoryCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=200)


class UserMemoryUpdateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=200)


class ResolveHitlRequest(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")


class ResumeChatRequest(BaseModel):
    approved: bool
    reason: str = ""
    message_id: int | None = None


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
    type: str = "text"  # text | embedding


class TestLlmRequest(BaseModel):
    provider: str = ""
    model: str = ""
    api_key: str = ""
    api_base: str = ""
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=16, le=128000)


class EmbeddingModelActionRequest(BaseModel):
    model: str
    download_provider: str | None = None


class McpServerCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = ""
    transport: str = "streamable_http"  # streamable_http | sse
    url: str = Field(..., min_length=1, max_length=500)
    headers: dict[str, str] = Field(default_factory=dict)
    category: str = "general"
    auth_type: str = "none"
    tool_prefix: str = Field(default="", max_length=40)
    enabled: bool = True
    require_approval: bool = False
    timeout_seconds: int = Field(default=30, ge=5, le=180)
    latency_ms: int = Field(default=0, ge=0, le=60000)
    hitl_tools: list[str] = Field(default_factory=list)
    disabled_tools: list[str] = Field(default_factory=list)
    cached_tools: list[dict[str, Any]] = Field(default_factory=list)
    cached_resources: list[dict[str, Any]] = Field(default_factory=list)
    cached_prompts: list[dict[str, Any]] = Field(default_factory=list)
    server_info: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)


class McpServerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    transport: str | None = None
    url: str | None = Field(default=None, min_length=1, max_length=500)
    headers: dict[str, str] | None = None
    category: str | None = None
    auth_type: str | None = None
    tool_prefix: str | None = Field(default=None, max_length=40)
    enabled: bool | None = None
    require_approval: bool | None = None
    timeout_seconds: int | None = Field(default=None, ge=5, le=180)
    latency_ms: int | None = Field(default=None, ge=0, le=60000)
    hitl_tools: list[str] | None = None
    disabled_tools: list[str] | None = None
    cached_tools: list[dict[str, Any]] | None = None
    cached_resources: list[dict[str, Any]] | None = None
    cached_prompts: list[dict[str, Any]] | None = None
    server_info: dict[str, Any] | None = None
    tags: list[str] | None = None


class McpDraftTestRequest(BaseModel):
    server_id: str | None = None
    name: str = "draft-probe"
    transport: str = "streamable_http"
    url: str = Field(..., min_length=1, max_length=500)
    auth_type: str = "none"
    headers: dict[str, str] = Field(default_factory=dict)
    tool_prefix: str = Field(default="", max_length=40)
    timeout_seconds: int = Field(default=30, ge=5, le=180)


class McpBatchTestRequest(BaseModel):
    enabled_only: bool = False


class McpToolInvokeRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


class McpServerOut(BaseModel):
    id: str
    name: str
    description: str
    transport: str
    url: str
    headers_masked: dict[str, str] = Field(default_factory=dict)
    category: str = "general"
    auth_type: str = "none"
    tool_prefix: str = ""
    enabled: bool
    require_approval: bool
    timeout_seconds: int
    latency_ms: int = 0
    hitl_tools: list[str] = Field(default_factory=list)
    disabled_tools: list[str] = Field(default_factory=list)
    cached_tools: list[dict[str, Any]] = Field(default_factory=list)
    cached_resources: list[dict[str, Any]] = Field(default_factory=list)
    cached_prompts: list[dict[str, Any]] = Field(default_factory=list)
    server_info: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    effective_tool_count: int = 0
    disabled_tool_count: int = 0
    resource_count: int = 0
    prompt_count: int = 0
    bound_agent_count: int = 0
    calls_7d: int = 0
    conflict_tools: list[str] = Field(default_factory=list)
    last_status: str
    last_error: str = ""
    last_checked_at: str | None = None
    created_at: str
    updated_at: str


# ── Folders & Artifacts ───────────────────────────────────────────────────


class FolderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    icon: str = Field(default="folder", max_length=40)
    color: str = Field(default="neutral", max_length=24)
    is_pinned: bool = False
    sort_order: int | None = None
    default_mode: str | None = None
    default_agent_id: str | None = None
    default_kb_ids: list[str] = Field(default_factory=list)
    system_prompt: str = Field(default="", max_length=4000)


class FolderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    icon: str | None = Field(default=None, max_length=40)
    color: str | None = Field(default=None, max_length=24)
    is_pinned: bool | None = None
    sort_order: int | None = None
    default_mode: str | None = None
    default_agent_id: str | None = None
    default_kb_ids: list[str] | None = None
    system_prompt: str | None = Field(default=None, max_length=4000)


class FolderReorderRequest(BaseModel):
    folder_ids: list[str] = Field(..., min_length=1, max_length=500)


class MoveConversationFolderRequest(BaseModel):
    folder_id: str | None = None


class ArtifactCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    conversation_id: str | None = None
    content_html: str = ""
    content_markdown: str = ""
    label: str = "v1 · 初始版本"


class ArtifactUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content_html: str | None = None
    content_markdown: str | None = None


class ArtifactVersionCreate(BaseModel):
    label: str = "手动保存版本"
    content_html: str | None = None
    content_markdown: str | None = None


class ArtifactSaveToKbRequest(BaseModel):
    kb_id: str = Field(..., min_length=1)


class ArtifactAiEditRequest(BaseModel):
    action: Literal[
        "polish", "expand", "shorten", "formal", "fix_grammar", "summarize_table", "custom"
    ] = "polish"
    instruction: str = Field(default="", max_length=2000)
    content_html: str | None = None
    content_markdown: str | None = None
    selected_text: str = Field(default="", max_length=20000)


# ── Prompts & Studio ──────────────────────────────────────────────────────


class PromptVariableSpec(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    label: str = Field(default="", max_length=80)
    type: Literal["string", "text", "number", "enum", "boolean", "json"] = "string"
    required: bool = False
    default: str = ""
    description: str = Field(default="", max_length=240)
    options: list[str] = Field(default_factory=list)


class PromptTestCaseSpec(BaseModel):
    id: str = Field(default="", max_length=64)
    name: str = Field(default="", max_length=120)
    message: str = Field(default="", max_length=4000)
    variable_values: dict[str, Any] = Field(default_factory=dict)
    expected: str = Field(default="", max_length=4000)
    kb_ids: list[str] = Field(default_factory=list)


class PromptCreate(BaseModel):
    name: str = Field(default="新建提示词", min_length=1, max_length=160)
    category: str = "自定义"
    description: str = ""
    visibility: str | None = None
    allowed_departments: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    is_pinned: bool = False
    system_message: str = ""
    user_template: str = ""
    variables: list[str] = Field(default_factory=list)
    variable_schema: list[dict[str, Any]] = Field(default_factory=list)
    variable_values: dict[str, Any] = Field(default_factory=dict)
    model_config_data: dict[str, Any] = Field(default_factory=dict, alias="model_config")
    default_kb_ids: list[str] = Field(default_factory=list)
    test_cases: list[dict[str, Any]] = Field(default_factory=list)
    tools: list[dict[str, Any]] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


class PromptUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    category: str | None = None
    description: str | None = None
    visibility: str | None = None
    allowed_departments: list[str] | None = None
    tags: list[str] | None = None
    is_pinned: bool | None = None
    system_message: str | None = None
    user_template: str | None = None
    variables: list[str] | None = None
    variable_schema: list[dict[str, Any]] | None = None
    variable_values: dict[str, Any] | None = None
    model_config_data: dict[str, Any] | None = Field(default=None, alias="model_config")
    default_kb_ids: list[str] | None = None
    test_cases: list[dict[str, Any]] | None = None
    tools: list[dict[str, Any]] | None = None

    model_config = {"populate_by_name": True}


class PromptPublishRequest(BaseModel):
    note: str = Field(default="", max_length=240)
    version_tag: str = Field(default="", max_length=40)
    updates: dict[str, Any] | None = None


class PromptRollbackRequest(BaseModel):
    as_draft: bool = False
    note: str = Field(default="", max_length=240)


class PromptStatusRequest(BaseModel):
    status: Literal["draft", "published", "archived"]


class PromptCloneRequest(BaseModel):
    name: str = Field(default="", max_length=160)
    visibility: str | None = None


class PromptImportRequest(BaseModel):
    payload: dict[str, Any]


class PromptGenerateRequest(BaseModel):
    idea: str = Field(..., min_length=1, max_length=2000)
    category: str = ""
    visibility: str | None = None
    target_model: str = ""
    format: Literal["text", "json_object", "json_schema"] = "text"


class PromptOptimizeRequest(BaseModel):
    goal: Literal["guardrails", "concise", "structured", "few_shot", "rag_citation", "custom"] = (
        "guardrails"
    )
    custom_instruction: str = Field(default="", max_length=1000)
    system_message: str | None = None
    user_template: str | None = None


class PromptRenderPreviewRequest(BaseModel):
    system_message: str | None = None
    user_template: str | None = None
    message: str = Field(default="", max_length=16000)
    variable_values: dict[str, Any] = Field(default_factory=dict)
    version: int | None = None


class PromptPlaygroundRequest(BaseModel):
    message: str = Field(default="", max_length=16000)
    variable_values: dict[str, Any] = Field(default_factory=dict)
    history: list[dict[str, str]] = Field(default_factory=list)
    model_override: str | None = None
    version: int | None = None
    draft_override: dict[str, Any] | None = None
    kb_ids: list[str] = Field(default_factory=list)
    top_k: int = Field(default=4, ge=1, le=20)


class PromptCompareRequest(BaseModel):
    message: str = Field(default="", max_length=16000)
    variable_values: dict[str, Any] = Field(default_factory=dict)
    compare_mode: Literal["models", "versions"] = "models"
    model_a: str | None = None
    model_b: str | None = None
    side_a: dict[str, Any] | None = None
    side_b: dict[str, Any] | None = None
    kb_ids: list[str] = Field(default_factory=list)
    top_k: int = Field(default=4, ge=1, le=20)


class PromptToEvalRequest(BaseModel):
    dataset_id: str | None = None
    new_dataset_name: str = ""
    category: str = "提示词回归"
    query: str = Field(..., min_length=1, max_length=4000)
    expected: str = ""
    context_hint: str = ""
    kb_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


# ── Agent Profiles ────────────────────────────────────────────────────────


class AgentProfileCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    role_label: str = "Custom"
    description: str = ""
    icon: str = "bot"
    color: str = "neutral"
    category: str = "通用助手"
    tags: list[str] = Field(default_factory=list)
    model: str = ""
    temperature: float = Field(default=0.4, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=64, le=128000)
    max_rounds: int = Field(default=5, ge=1, le=20)
    retrieval_mode: str = "hybrid"
    top_k: int = Field(default=6, ge=1, le=30)
    vector_weight: float = Field(default=0.65, ge=0.0, le=1.0)
    rrf_k: int = Field(default=60, ge=1, le=200)
    score_threshold: float = Field(default=0.0, ge=0.0, le=1.0)
    use_rerank: bool = True
    rerank_model: str = "bge-reranker-v2-m3"
    system_prompt: str = ""
    strict_citation: bool = False
    welcome_message: str = ""
    starter_prompts: list[str] = Field(default_factory=list)
    prompt_template_id: str | None = None
    kb_ids: list[str] = Field(default_factory=list)
    mcp_ids: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    hitl_tools: list[str] = Field(default_factory=list)
    visibility: str = "public"
    allowed_departments: list[str] = Field(default_factory=list)
    require_hitl: bool = True
    status: str = "active"
    is_default: bool = False


class AgentProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    role_label: str | None = None
    description: str | None = None
    icon: str | None = None
    color: str | None = None
    category: str | None = None
    tags: list[str] | None = None
    model: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=0, le=128000)
    max_rounds: int | None = Field(default=None, ge=1, le=20)
    retrieval_mode: str | None = None
    top_k: int | None = Field(default=None, ge=1, le=30)
    vector_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    rrf_k: int | None = Field(default=None, ge=1, le=200)
    score_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    use_rerank: bool | None = None
    rerank_model: str | None = None
    system_prompt: str | None = None
    strict_citation: bool | None = None
    welcome_message: str | None = None
    starter_prompts: list[str] | None = None
    prompt_template_id: str | None = None
    kb_ids: list[str] | None = None
    mcp_ids: list[str] | None = None
    tools: list[str] | None = None
    hitl_tools: list[str] | None = None
    visibility: str | None = None
    allowed_departments: list[str] | None = None
    require_hitl: bool | None = None
    status: str | None = None
    is_default: bool | None = None


class AgentPublishRequest(BaseModel):
    note: str = Field(default="", max_length=240)
    updates: dict[str, Any] | None = None


class AgentStatusRequest(BaseModel):
    status: Literal["active", "disabled"]


class AgentImportRequest(BaseModel):
    payload: dict[str, Any]


class AgentPlaygroundRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=16000)
    session_id: str = Field(default="", max_length=80)
    mode: Literal["agent", "rag"] = "agent"
    kb_ids: list[str] = Field(default_factory=list)
    draft_override: dict[str, Any] | None = None
    history: list[dict[str, str]] = Field(default_factory=list)


class AgentPlaygroundResumeRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=80)
    approved: bool
    reason: str = Field(default="", max_length=500)
    kb_ids: list[str] = Field(default_factory=list)
    draft_override: dict[str, Any] | None = None


class UserSessionOut(BaseModel):
    id: str
    ip_address: str = ""
    user_agent: str = ""
    created_at: str
    expires_at: str
    is_revoked: bool = False
    is_current: bool = False
    status: str  # active | replaced | revoked | expired


# ── Workspaces ────────────────────────────────────────────────────────────


class ActiveWorkspaceRequest(BaseModel):
    workspace_id: str = Field(..., min_length=1)


class WorkspaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    slug: str | None = Field(default=None, max_length=80)
    monthly_token_quota: int = Field(default=68_000_000, ge=100_000, le=1_000_000_000)
    quota_enforce: bool = False
    monthly_budget_usd: float | None = Field(default=None, ge=1.0, le=1_000_000.0)
    quota_alert_threshold: int = Field(default=80, ge=50, le=99)
    sso_conflict_enabled: bool = True
    hitl_enforced: bool = True


class WorkspaceSettingsUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    is_default: bool | None = None
    monthly_token_quota: int | None = Field(default=None, ge=100_000, le=1_000_000_000)
    quota_enforce: bool | None = None
    monthly_budget_usd: float | None = Field(default=None, ge=1.0, le=1_000_000.0)
    clear_monthly_budget_usd: bool = False
    quota_alert_threshold: int | None = Field(default=None, ge=50, le=99)
    sso_conflict_enabled: bool | None = None
    fernet_mask_enabled: bool | None = None
    hitl_enforced: bool | None = None


# ── Usage, Quotas & Model Pricing ─────────────────────────────────────────


class WorkspaceQuotaUpdateRequest(BaseModel):
    workspace_id: str | None = None
    monthly_token_quota: int | None = Field(default=None, ge=100_000, le=1_000_000_000)
    monthly_budget_usd: float | None = Field(default=None, ge=1.0, le=1_000_000.0)
    clear_monthly_budget_usd: bool = False
    quota_enforce: bool | None = None
    quota_alert_threshold: int | None = Field(default=None, ge=50, le=99)


class DepartmentQuotaUpsertRequest(BaseModel):
    department: str = Field(..., min_length=1, max_length=100)
    monthly_token_quota: int | None = Field(default=None, ge=1_000, le=1_000_000_000)
    clear_monthly_token_quota: bool = False
    monthly_budget_usd: float | None = Field(default=None, ge=1.0, le=1_000_000.0)
    clear_monthly_budget_usd: bool = False
    quota_enforce: bool = False
    alert_threshold: int = Field(default=80, ge=50, le=99)
    note: str = Field(default="", max_length=240)


class ModelPricingUpsertRequest(BaseModel):
    model_pattern: str = Field(..., min_length=1, max_length=120)
    display_name: str = Field(default="", max_length=120)
    provider: str = Field(default="", max_length=40)
    input_price_per_m: float = Field(default=0.0, ge=0.0, le=10_000.0)
    output_price_per_m: float = Field(default=0.0, ge=0.0, le=10_000.0)
    enabled: bool = True


class CostRecalculateRequest(BaseModel):
    days: int | None = Field(default=30, ge=1, le=3650)
    model: str = Field(default="", max_length=120)
    dry_run: bool = False


# ── API Keys & Evaluations ────────────────────────────────────────────────


class ApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    owner_type: Literal["workspace", "personal"] = "workspace"
    scopes: list[str] = Field(default_factory=lambda: ["chat:stream", "knowledge:read"])
    rate_limit_rpm: int | None = Field(default=None, ge=1, le=6000)
    monthly_token_quota: int | None = Field(default=None, ge=1_000, le=1_000_000_000)
    expires_at: str | None = None
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)
    allowed_ips: list[str] = Field(default_factory=list)
    allowed_kb_ids: list[str] = Field(default_factory=list)
    allowed_models: list[str] = Field(default_factory=list)


class ApiKeyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    scopes: list[str] | None = None
    rate_limit_rpm: int | None = Field(default=None, ge=1, le=6000)
    monthly_token_quota: int | None = Field(default=None, ge=1_000, le=1_000_000_000)
    clear_monthly_token_quota: bool = False
    expires_at: str | None = None
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)
    clear_expires_at: bool = False
    allowed_ips: list[str] | None = None
    allowed_kb_ids: list[str] | None = None
    allowed_models: list[str] | None = None


class ApiKeyToggleRequest(BaseModel):
    enabled: bool


class ApiKeyRotateRequest(BaseModel):
    grace_period_hours: int = Field(default=0, ge=0, le=720)
    new_name: str | None = Field(default=None, max_length=120)


class ApiKeyBatchIdsRequest(BaseModel):
    ids: list[str] = Field(..., min_length=1, max_length=100)


class ApiKeyVerifyRequest(BaseModel):
    raw_key: str = ""


class OpenAIChatMessage(BaseModel):
    model_config = ConfigDict(extra="allow")

    role: str = "user"
    content: str | list[dict[str, Any]] | None = ""


class OpenAIChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str = ""
    messages: list[OpenAIChatMessage] = Field(default_factory=list)
    stream: bool = False
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=128000)
    kb_ids: list[str] | None = None
    mode: Literal["rag", "agent", "direct"] = "rag"
    include_sources: bool = False
    stream_options: dict[str, Any] | None = None


class TraceToEvalCaseRequest(BaseModel):
    dataset_id: str | None = None
    new_dataset_name: str = Field(default="", max_length=160)
    category: str = Field(default="线上回归", max_length=80)
    input: str = Field(default="", max_length=4000)
    expected: str = Field(default="", max_length=4000)
    context_hint: str = Field(default="", max_length=2000)
    tags: list[str] = Field(default_factory=lambda: ["from-trace"])


class AuditCleanupRequest(BaseModel):
    target: Literal["traces", "audit_logs", "both"] = "traces"
    older_than_days: int = Field(..., ge=7, le=3650)
    status_filter: Literal["all", "error_only"] = "all"


class EvalCaseSpecInput(BaseModel):
    id: str = ""
    category: str = "通用"
    input: str = ""
    expected: str = ""
    context_hint: str = ""
    tags: list[str] = Field(default_factory=list)


class EvalDatasetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    default_kb_ids: list[str] = Field(default_factory=list)
    cases: list[dict[str, Any]] = Field(default_factory=list)


class EvalDatasetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    tags: list[str] | None = None
    default_kb_ids: list[str] | None = None
    cases: list[dict[str, Any]] | None = None


class EvalDatasetImportRequest(BaseModel):
    format: Literal["csv", "jsonl", "json"] = "csv"
    content: str = Field(..., min_length=1)
    mode: Literal["append", "replace"] = "append"


class EvalDatasetGenerateRequest(BaseModel):
    topic: str = Field(default="", max_length=500)
    kb_ids: list[str] = Field(default_factory=list)
    count: int = Field(default=5, ge=1, le=20)
    categories: list[str] = Field(default_factory=list)


class EvalSideConfigInput(BaseModel):
    target_type: Literal["prompt", "agent", "custom"] = "custom"
    prompt_id: str | None = None
    prompt_version: int | None = None
    agent_id: str | None = None
    system_prompt: str = ""
    model: str = ""
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    kb_ids: list[str] = Field(default_factory=list)
    retrieval_mode: Literal["none", "hybrid", "vector", "keyword"] = "none"
    top_k: int = Field(default=5, ge=1, le=20)
    use_rerank: bool = True


class EvalJudgeConfigInput(BaseModel):
    model: str = ""
    pass_threshold: int = Field(default=80, ge=0, le=100)
    max_cases: int = Field(default=50, ge=1, le=100)
    concurrency: int = Field(default=3, ge=1, le=5)
    custom_rubric: str = ""
    swap_positions: bool = True


class EvalRunCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    dataset_id: str | None = None
    dataset_name: str = ""
    baseline_label: str = "Baseline"
    candidate_label: str = "Candidate"
    baseline_prompt_id: str | None = None
    candidate_prompt_id: str | None = None
    baseline_config: EvalSideConfigInput | None = None
    candidate_config: EvalSideConfigInput | None = None
    judge_config: EvalJudgeConfigInput | None = None
    allow_simulated: bool = False


class EvalRunRerunRequest(BaseModel):
    mode: Literal["clone", "retry_failed"] = "clone"
    name: str | None = None


class EvalCaseReviewRequest(BaseModel):
    score_a: int | None = Field(default=None, ge=0, le=100)
    score_b: int | None = Field(default=None, ge=0, le=100)
    winner: Literal["baseline", "candidate", "tie"] | None = None
    note: str = Field(default="", max_length=1000)
    clear: bool = False


# ── Background Jobs (Batches) ─────────────────────────────────────────────


class JobBatchRetryRequest(BaseModel):
    job_ids: list[str] = Field(default_factory=list)
    retry_all_failed: bool = False


class JobCleanupRequest(BaseModel):
    statuses: list[Literal["completed", "failed", "cancelled"]] = Field(
        default_factory=lambda: ["completed", "failed", "cancelled"]
    )
    older_than_days: int = Field(default=0, ge=0, le=3650)
    job_ids: list[str] = Field(default_factory=list)


class JobCancelRequest(BaseModel):
    force: bool = False


