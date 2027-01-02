"""Application configuration via pydantic-settings."""

from __future__ import annotations

import os
from functools import lru_cache

# Must be set before any huggingface_hub / fastembed import so byte-level
# progress reporting works reliably across hf-mirror and avoids Xet issues.
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ["HF_HUB_DISABLE_XET"] = "1"

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "企业 AI 知识助手"
    app_version: str = "2.5.0"
    environment: str = "production"
    testing: bool = False
    debug: bool = False
    log_level: str = "INFO"
    cors_origins: str = "*"

    # Database (PostgreSQL 17 + psycopg3)
    database_url: str = Field(
        default="postgresql+psycopg://app:app123@postgres:5432/enterprise_ai",
        validation_alias="DATABASE_URL",
    )
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # Valkey / Redis
    redis_url: str = "redis://redis:6379/0"
    use_inmemory_redis: bool = False
    taskiq_inmemory: bool = False

    # Auth & Security
    jwt_secret_key: str = ""
    encryption_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    login_max_attempts: int = 5
    login_lockout_seconds: int = 300
    login_attempt_window_seconds: int = 600
    login_ip_rate_limit_per_min: int = 30

    # Reverse-proxy trust (number of trusted proxies appending to X-Forwarded-For)
    trust_proxy_headers: bool = True
    trusted_proxy_count: int = 1

    # Storage
    storage_backend: str = "local"
    upload_dir: str = "/app/data/documents"
    avatar_dir: str = "/app/data/avatars"
    max_upload_size_mb: int = 100
    max_avatar_size_mb: int = 5

    # Default Admin Seed
    default_admin_username: str = "admin"
    default_admin_password: str = "Admin@123"
    default_admin_employee_id: str = "ADM-000001"
    default_admin_display_name: str = "系统管理员"

    # External Search
    searxng_url: str = "http://searxng:8080"

    # HuggingFace / FastEmbed
    hf_endpoint: str = "https://hf-mirror.com"
    hf_hub_disable_xet: str = "1"
    fastembed_cache_dir: str = "/root/.cache/fastembed"

    # Default LLM config (overridable via DB system_configs)
    llm_provider: str = "openai"
    llm_model: str = "gpt-4o-mini"
    llm_api_key: str = ""
    llm_api_base: str = "https://api.openai.com/v1"
    llm_temperature: float = 0.1
    llm_max_tokens: int = 4096

    # Default Embedding config
    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_api_key: str = ""
    embedding_api_base: str = ""

    # Default Reranker config
    rerank_provider: str = "none"  # none | api | local
    rerank_model: str = ""
    rerank_api_key: str = ""
    rerank_api_base: str = ""
    rerank_top_n: int = 20

    # Default Chunking & Retrieval
    chunk_size: int = 1000
    chunk_overlap: int = 200
    retrieval_mode: str = "hybrid"  # hybrid | vector | keyword
    top_k: int = 5
    score_threshold: float = 0.0
    rrf_vector_weight: float = 1.0
    rrf_keyword_weight: float = 1.0

    # Default Agent Behavior
    system_prompt: str = (
        "你是企业 AI 知识助手。请优先基于企业知识库检索结果回答问题，并清晰标注引用来源。"
        "如知识库无相关信息，请结合工具或明确告知用户。回答简洁、准确、结构清晰。"
    )
    max_tool_rounds: int = 5
    enable_knowledge_search: bool = True
    enable_web_search: bool = True
    enable_summarize: bool = True
    enable_time_tool: bool = True
    enable_mcp_tools: bool = True
    enable_checkpointer: bool = True
    enable_hitl: bool = True

    # Observability
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "enterprise-ai-assistant"
    langsmith_tracing: bool = False

    @model_validator(mode="after")
    def validate_secrets(self) -> Settings:
        if not self.jwt_secret_key:
            # Allow seamless import in tests when TESTING=true (never in production)
            if self.testing and self.environment.lower() != "production":
                self.jwt_secret_key = "test-only-insecure-secret-key-do-not-use-in-prod"
            else:
                raise ValueError(
                    "CRITICAL: JWT_SECRET_KEY environment variable is not set. "
                    "Generate one with: openssl rand -hex 32"
                )
        if not self.testing and len(self.jwt_secret_key) < 32:
            raise ValueError(
                "CRITICAL: JWT_SECRET_KEY is too short (min 32 chars). "
                "Generate one with: openssl rand -hex 32"
            )
        # Keep compatibility if someone passes legacy DB_URL env var
        legacy_db_url = os.environ.get("DB_URL")
        if legacy_db_url and "DATABASE_URL" not in os.environ:
            self.database_url = legacy_db_url.replace("postgresql+asyncpg://", "postgresql+psycopg://")
        elif self.database_url.startswith("postgresql+asyncpg://"):
            self.database_url = self.database_url.replace(
                "postgresql+asyncpg://", "postgresql+psycopg://", 1
            )
        if self.embedding_model.startswith("local/"):
            self.embedding_provider = "local"
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def psycopg_conninfo(self) -> str:
        """Plain libpq/psycopg3 connection string for AsyncPostgresSaver."""
        url = self.database_url
        for prefix in ("postgresql+psycopg://", "postgresql+asyncpg://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql://" + url[len(prefix) :]
        return url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
