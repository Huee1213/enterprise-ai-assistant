# 企业 AI 知识助手 v2.0

> **基于 Python 3.12 + `uv` + FastAPI + LangChain/LangGraph 1.x + MCP + PostgreSQL 17 (`pgvector`) + Valkey 8 + Taskiq + Vue 3.5 / TypeScript 6 / Vite 8 / Tailwind CSS v4 / shadcn-vue 的现代企业级 AI 知识助手与 Agent 平台。**

---

## 核心特性

- **现代 Python 工程化底座** — `uv` (`pyproject.toml` + `uv.lock`)、`src/app/` Clean Modular Monolith 分层架构、`SQLAlchemy 2.0 Async (psycopg3)`、`Alembic` 版本化迁移、`Ruff`、`Pytest` 自动化测试。
- **现代 Vue 3 前端与工程化门禁** — Vue 3.5 + TypeScript 6 + Vite 8 + Pinia 4 + Pinia Colada 2 + Vue Router 5 + Tailwind CSS v4 + shadcn-vue（Reka UI）+ `@lucide/vue` + `vue-sonner`，统一「星芒智核」品牌图标与 CSS 过渡体系，配套 ESLint 10、Prettier 3、Vitest 5 + jsdom 以及 GitHub Actions CI（`.github/workflows/frontend-ci.yml`）。
- **PostgreSQL 17 + `pgvector` 混合检索一体化** — 彻底移除重型 Milvus 与本地 `registry.json`；使用 `pgvector`（动态维度表达式部分 HNSW 索引 + `hnsw.iterative_scan`）与 `jieba` 中英文预分词 + `tsvector` GIN + `pg_trgm` 在单条 SQL CTE 内完成 RRF 融合召回，索引层强一致 ACL 过滤，支持可插拔 Reranker（API / 本地 FastEmbed CrossEncoder）。
- **多知识库与 ACL 权限隔离** — 支持公共 / 受限知识库管理、成员访问授权、多格式解析（PDF `pymupdf4llm` / DOCX / XLSX / CSV / HTML / MD / TXT）、内嵌「检索测试（Playground）」，并保留 PDF/DOCX/CSV/Markdown 在线预览。
- **Taskiq 异步任务中心** — 基于 Valkey / Redis Streams（ACK 持久化）异步执行文档解析、分块、向量化、全量重索引与后台记忆提取，实时通过 SSE 推送进度并支持失败重试。
- **LangChain 1.x + LangGraph 1.x + MCP** — 显式 `StateGraph` 编排、`init_chat_model` 统一多供应商模型工厂（OpenAI / DeepSeek / Anthropic / OpenRouter / Ollama）、真实 `AsyncPostgresSaver` 会话持久化、动态接入远程 **MCP（Streamable HTTP / SSE）** 工具生态与 **HITL 敏感工具人工审批中断/恢复**。
- **企业级安全与可观测** — `pwdlib[argon2]`（Argon2id）密码哈希、**30m Access Token + 7d Refresh Token 轮换**、Valkey 单点登录冲突检测（409 弹窗 + `SESSION_REVOKED` 跨设备踢出）、Fernet 数据库密钥加密落盘、Valkey Pub/Sub 跨 Worker 配置热同步、`structlog` + `X-Request-ID` + 可选 OpenTelemetry、操作审计日志与 LLM Token / TTFT / 延迟监控看板。
- **流畅对话与管理后台体验** — 对话页采用无边框阅读式排版、圆角可复制 Markdown 表格、行内问题编辑、知识库范围多选与 `Agent 模式 / 纯 RAG 模式` 切换、HITL 工具审批卡片、引用来源悬停详情与 Token/耗时提示；管理后台提供「总览（含近 7 天趋势）」「知识库管理 / 检索测试」「用户管理（模块化弹窗 + 批量导入 + 记忆数据管理）」「智能体配置（混合检索/重排/MCP/Checkpointer/HITL）」「MCP 工具服务」「审计与用量监控」。

---

## 技术栈

| 层级 | 技术选型 |
|------|----------|
| **运行时与包管理** | Python 3.12+, `uv`, Ruff, Pytest |
| **Web 框架** | FastAPI, Pydantic v2, pydantic-settings, Uvicorn, sse-starlette |
| **数据库与向量检索** | PostgreSQL 17 (`pgvector/pgvector:pg17`), SQLAlchemy 2.0 Async, `psycopg[binary,pool]` v3, Alembic, `jieba` + `tsvector` GIN + RRF |
| **AI / Agent 编排** | LangChain 1.x (`init_chat_model`), LangGraph 1.x (`StateGraph`, `AsyncPostgresSaver`, `interrupt/Command`), `langchain-mcp-adapters`, FastEmbed |
| **异步任务与缓存** | Taskiq (`RedisStreamBroker`), Valkey 8 (`redis.asyncio`) |
| **安全与可观测** | `pwdlib[argon2]`, PyJWT (Access/Refresh), `cryptography` (Fernet), `structlog`, OpenTelemetry |
| **搜索引擎** | SearXNG（自托管元搜索引擎） |
| **前端** | Vue 3.5 + TypeScript 6 + Vite 8 + Pinia 4 + Pinia Colada 2 + Vue Router 5 + Tailwind CSS v4 + shadcn-vue (Reka UI) + `@lucide/vue` + `vue-sonner` + Axios |
| **前端工程化** | ESLint 10, Prettier 3, Vitest 5 (`@vue/test-utils` + `jsdom`), GitHub Actions CI |
| **部署** | Docker Compose（6 个服务：postgres / redis / searxng / backend / worker / frontend） |

---

## 快速开始（Docker Compose）

```bash
cp .env.example .env
cp searxng/settings.yml.example searxng/settings.yml
# 修改 searxng/settings.yml 中的 secret_key
# 在 .env 中设置 JWT_SECRET_KEY (openssl rand -hex 32) 与 LLM_API_KEY

docker compose up -d --build
docker compose ps
curl http://localhost:8000/health
```

- 前端入口：`http://localhost`
- 后端 API 与 OpenAPI 文档：`http://localhost:8000/docs`
- 默认超级管理员：`admin` / 工号 `ADM-000001` / 初始密码 `Admin@123`（首次登录后请立即修改密码）

---

## 本地开发与验证

### 后端（`backend/`）

```bash
uv sync --all-groups
uv run ruff check src tests
uv run pytest -v
# 启动开发服务（需 PostgreSQL 17 + Valkey 与 JWT_SECRET_KEY）
uv run uvicorn app.main:app --reload --port 8000
# 启动异步 Worker
uv run taskiq worker app.workers.broker:broker --workers 2
```

### 前端（`frontend/`）

```bash
npm ci
npm run dev
# 执行完整门禁检查（typecheck + lint + format:check + test + build）
npm run check
```

---

## 主要 API 命名空间（`/api/v1`）

| 模块 | 前缀 | 说明 |
|------|------|------|
| **健康检查** | `/health`, `/api/v1/health` | 检测 PostgreSQL/pgvector、Valkey、Taskiq Worker、SearXNG、LLM、Embedding |
| **认证与个人资料** | `/api/v1/auth/*` | 登录/强登/Refresh 轮换/登出、个人资料、头像上传、管理员权限 |
| **用户与记忆管理** | `/api/v1/users/*` | 用户 CRUD、CSV/XLSX 批量导入、员工数据/记忆管理 |
| **知识库与混合检索** | `/api/v1/knowledge/*` | 多知识库 CRUD/ACL、异步文档上传/SSE 进度/重试/预览、`retrieve-test` |
| **对话与 HITL** | `/api/v1/chat/*` | 流式 SSE 对话、HITL 审批恢复 (`/conversations/{id}/resume`)、标题与历史管理 |
| **智能体与嵌入配置** | `/api/v1/agent/config/*` | 分区配置（Fernet 加密）、拉取模型、FastEmbed SSE 下载、异步全量重索引 |
| **MCP 工具服务** | `/api/v1/mcp/servers/*` | 远程 MCP Server CRUD、连通性测试与工具自动发现 |
| **审计与用量监控** | `/api/v1/audit/*` | 总览统计（近 7 天趋势）、操作审计日志、LLM 调用 Token/TTFT/延迟明细 |

---

## 许可

本项目采用 [MIT License](LICENSE) 许可。
