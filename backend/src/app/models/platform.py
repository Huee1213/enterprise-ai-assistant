"""Platform v2.5 ORM models: Prompts, Agent Profiles, API Keys, Background Jobs, and Evaluations."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, JSONBType


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    monthly_token_quota: Mapped[int] = mapped_column(Integer, default=68_000_000, nullable=False)
    quota_enforce: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    monthly_budget_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    quota_alert_threshold: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    sso_conflict_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    fernet_mask_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    hitl_enforced: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )


class PromptTemplate(Base):
    __tablename__ = "prompt_templates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(60), default="自定义", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    owner_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    author_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    visibility: Mapped[str] = mapped_column(String(20), default="workspace", nullable=False)
    allowed_departments: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    tags: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False, index=True)
    current_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    system_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    user_template: Mapped[str] = mapped_column(Text, default="", nullable=False)
    variables: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    variable_schema: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    variable_values: Mapped[dict] = mapped_column(JSONBType, default=dict, nullable=False)
    model_cfg: Mapped[dict] = mapped_column("model_config", JSONBType, default=dict, nullable=False)
    default_kb_ids: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    test_cases: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    tools: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )


class PromptVersion(Base):
    __tablename__ = "prompt_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prompt_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("prompt_templates.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    version_tag: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="published", nullable=False)
    author_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    author_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    note: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    system_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    user_template: Mapped[str] = mapped_column(Text, default="", nullable=False)
    variables: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    variable_schema: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    variable_values: Mapped[dict] = mapped_column(JSONBType, default=dict, nullable=False)
    model_cfg: Mapped[dict] = mapped_column("model_config", JSONBType, default=dict, nullable=False)
    default_kb_ids: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    tags: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    tools: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )


class AgentProfile(Base):
    __tablename__ = "agent_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    role_label: Mapped[str] = mapped_column(String(80), default="Custom", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    icon: Mapped[str] = mapped_column(String(40), default="bot", nullable=False)
    color: Mapped[str] = mapped_column(String(24), default="neutral", nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="通用助手", nullable=False)
    tags: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    model: Mapped[str] = mapped_column(String(120), default="gpt-4.1", nullable=False)
    temperature: Mapped[float] = mapped_column(Float, default=0.4, nullable=False)
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_rounds: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    retrieval_mode: Mapped[str] = mapped_column(String(20), default="hybrid", nullable=False)
    top_k: Mapped[int] = mapped_column(Integer, default=6, nullable=False)
    vector_weight: Mapped[float] = mapped_column(Float, default=0.65, nullable=False)
    rrf_k: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    score_threshold: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    use_rerank: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    rerank_model: Mapped[str] = mapped_column(
        String(120), default="bge-reranker-v2-m3", nullable=False
    )
    system_prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    strict_citation: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    welcome_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    starter_prompts: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    prompt_template_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("prompt_templates.id", ondelete="SET NULL"), nullable=True
    )
    kb_ids: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    mcp_ids: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    tools: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    hitl_tools: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    visibility: Mapped[str] = mapped_column(String(80), default="public", nullable=False)
    allowed_departments: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    require_hitl: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )


class AgentVersion(Base):
    __tablename__ = "agent_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("agent_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="published", nullable=False)
    author_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    author_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    note: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONBType, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )



class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    owner_type: Mapped[str] = mapped_column(
        String(20), default="workspace", nullable=False, index=True
    )
    key_prefix: Mapped[str] = mapped_column(String(40), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    scopes: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    rate_limit_rpm: Mapped[int] = mapped_column(Integer, default=120, nullable=False)
    monthly_token_quota: Mapped[int | None] = mapped_column(Integer, nullable=True)
    allowed_ips: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    allowed_kb_ids: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    allowed_models: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_ip: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rotated_from_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )


class BackgroundJob(Base):
    __tablename__ = "background_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    job_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="queued", nullable=False, index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    triggered_by: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    logs: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    job_metadata: Mapped[dict] = mapped_column("metadata", JSONBType, default=dict, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )


class EvalDataset(Base):
    __tablename__ = "eval_datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    tags: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    default_kb_ids: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    cases: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    created_by: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    dataset_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("eval_datasets.id", ondelete="SET NULL"), nullable=True, index=True
    )
    dataset_name: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    baseline_label: Mapped[str] = mapped_column(String(120), default="Baseline", nullable=False)
    candidate_label: Mapped[str] = mapped_column(String(120), default="Candidate", nullable=False)
    baseline_prompt_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    candidate_prompt_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    baseline_config: Mapped[dict] = mapped_column(JSONBType, default=dict, nullable=False)
    candidate_config: Mapped[dict] = mapped_column(JSONBType, default=dict, nullable=False)
    judge_config: Mapped[dict] = mapped_column(JSONBType, default=dict, nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(20), default="live", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="completed", nullable=False, index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed_cases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_cases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pass_rate_a: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pass_rate_b: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_score_a: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_score_b: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_latency_a: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_latency_b: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    metrics: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    cases: Mapped[list] = mapped_column(JSONBType, default=list, nullable=False)
    summary: Mapped[dict] = mapped_column(JSONBType, default=dict, nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DepartmentQuota(Base):
    __tablename__ = "department_quotas"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    department: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    monthly_token_quota: Mapped[int | None] = mapped_column(Integer, nullable=True)
    monthly_budget_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    quota_enforce: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    alert_threshold: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    note: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )


class ModelPricingRule(Base):
    __tablename__ = "model_pricing_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    model_pattern: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    provider: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    input_price_per_m: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    output_price_per_m: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, server_default=func.now()
    )
