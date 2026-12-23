# AGENTS.md

本文件为 AI 编码助手提供本仓库（v2.0 架构）的说明、常用命令与开发约定。

## 项目概览

**企业 AI 知识助手 v2.0（enterprise-ai-assistant）** 是一个基于 **Python 3.12 + `uv` + FastAPI + LangChain/LangGraph 1.x + MCP + PostgreSQL 17 (`pgvector`) + Valkey 8 + Taskiq + Vue 3.5 / TypeScript 6 / Vite 8 / Tailwind CSS v4 / shadcn-vue** 的现代企业级 AI 知识助手与 Agent 平台。

### Docker Compose 服务

| 服务 | 说明 |
|------|------|
| `postgres` | `pgvector/pgvector:pg17`，关系数据 + `pgvector` 动态维度向量 + `tsvector` 全文 + LangGraph Checkpointer |
| `redis` | `valkey/valkey:8-alpine`，会话令牌、Pub/Sub 配置热同步、进度推送、Taskiq Streams Broker、Worker 心跳 |
| `searxng` | 自托管元搜索（端口 `8080`） |
| `backend` | FastAPI + Uvicorn（`uv` Python 3.12，启动前 `alembic upgrade head`，端口 `8000`） |
| `worker` | 复用 backend 镜像执行 `taskiq worker app.workers.broker:broker --workers 2` |
| `frontend` | Nginx 托管 Vue 3 SPA，反代 `/api/`（关闭缓冲支持 SSE）与 `/health` |

## 目录结构

```text
enterprise-ai-assistant/
├── .editorconfig
├── .github/workflows/frontend-ci.yml
├── backend/
│   ├── pyproject.toml            # uv / hatchling (src layout), ruff, pytest 配置
│   ├── uv.lock
│   ├── alembic.ini & alembic/    # Alembic 异步迁移（0001_initial_schema.py）
│   ├── Dockerfile & entrypoint.sh
│   ├── src/app/
│   │   ├── main.py               # FastAPI 应用工厂与 lifespan
│   │   ├── core/                 # config, database, redis, security, logging, exceptions, storage, permissions, telemetry
│   │   ├── models/               # SQLAlchemy 2.0 ORM (user, knowledge, chat, config, audit)
│   │   ├── schemas/              # Pydantic v2 DTO
│   │   ├── services/             # auth, user, knowledge, retrieval, embedding, config, mcp, memory, audit
│   │   ├── agent/                # llm_factory, checkpointer, mcp_client, tools, graph (StateGraph + HITL)
│   │   ├── documents/            # parser (pymupdf4llm/docx/xlsx/csv/html/md/txt), chunker (jieba)
│   │   ├── workers/              # broker (RedisStreamBroker / InMemoryBroker), tasks
│   │   └── api/                  # deps.py + v1/{auth,users,knowledge,chat,agent_config,mcp,audit,health}.py
│   └── tests/                    # pytest-asyncio 测试套件（SQLite + InMemoryRedis + InMemoryBroker）
├── frontend/
│   ├── .env.example              # VITE_API_PROXY_TARGET
│   ├── eslint.config.mjs         # ESLint 10
│   ├── .prettierrc.json          # Prettier 3 (semi: false)
│   ├── vitest.config.ts          # Vitest 5 + jsdom
│   ├── vite.config.ts            # Vite 8 + Tailwind CSS v4 + 代理 /api 与 /health
│   └── src/
│       ├── api/                  # client (Refresh 轮换队列), sse, auth/users, knowledge, documents, chat, agentConfig, mcp, audit, health
│       ├── queries/              # Pinia Colada 2 查询/缓存（health, documents/kb, users, agentConfig, chat, mcp, audit）
│       ├── stores/               # Pinia 4（auth, chat, theme）
│       ├── composables/          # useAgentConfig, useTabDirection
│       ├── components/
│       │   ├── ui/               # shadcn-vue (Reka UI) 基础组件
│       │   ├── admin/{agent,users}/
│       │   ├── agent/AgentDebugPanel.vue
│       │   ├── chat/             # ChatContainer, ChatInput (模式+KB选择器), ChatMessage (HITL审批+引用+Token用量)
│       │   ├── documents/        # DocumentUpload, DocumentList, DocumentDetailDialog, KnowledgeBaseDialog, RetrievalPlayground
│       │   ├── common/           # BrandIcon, ConfigTooltip, ConfirmDialog, PermissionSelector, ProfileEditor
│       │   └── layout/           # Sidebar, ThemeToggle
│       ├── utils/                # avatar, csv, format, markdown (marked+highlight.js+DOMPurify), password
│       └── views/                # LoginView, ChatView, AdminLayout, AdminDashboard, DocumentsView (多知识库+召回测试), AdminUsers, AdminAgentConfig, AdminMcpView, AdminAuditView
├── docker-compose.yml
└── .env.example
```

## 常用验证命令

```bash
# 后端代码规范与测试
cd backend
uv sync --all-groups
uv run ruff check src tests
uv run pytest -v

# 前端工程化检查与构建（与 .github/workflows/frontend-ci.yml 一致）
cd frontend
npm ci
npm run check   # typecheck && lint && format:check && test && build

# Docker Compose 语法检查
docker compose config --quiet
```

## 核心约定

- **数据库迁移**：所有 Schema 变更必须通过 `backend/alembic/versions/` 管理；`core/database.py` 中使用可移植类型 `JSONBType`、`TSVectorType`、`VectorType`，确保生产走 PostgreSQL 原生类型，测试走 SQLite。
- **动态维度 `pgvector` 安全**：拼接表达式索引与 `vector({D})` cast 前，必须校验 `1 <= int(dim) <= 4000`；`SET LOCAL hnsw.iterative_scan` 必须包在 savepoint (`db.begin_nested()`) 中。
- **安全与密钥**：密码使用 `pwdlib[argon2]`（Argon2id）；数据库 API Key 与 MCP Headers 经 Fernet 加密存储、API 返回经 `mask_secret()` 脱敏；保存含掩码字符 `•` 的字段必须保留原有密钥。
- **配置热同步**：修改/重置 `system_configs` 必须经 `config_service` 广播 Valkey Pub/Sub `config:invalidated`。
- **认证与 RBAC**：Access Token (30m) + Refresh Token (7d) 轮换，单点登录冲突返回 `409 SESSION_CONFLICT`，被踢出返回 `401 SESSION_REVOKED`。前端统一使用 `api/client.ts` 的 `apiClient`（`baseURL: '/api/v1'`）复用自动续期队列与 `stale-session` 弹窗；SSE 流统一经 `api/sse.ts` 处理（支持 GET/POST 与一次 401 自动续期重试）；`stores/auth.ts` 兼容 `documents.*` ↔ `knowledge.*` 双向权限别名。
- **文件与路径安全**：所有文件访问必须通过 `core/storage.py` 的 `resolve_path()` 校验，且头像 URL 仅允许 `/api/files/avatars/` 或 `http(s)://`。
- **前端工程约定**：
  - 使用 `@/` 别名指向 `frontend/src/`；UI 基于 Tailwind CSS v4（`src/styles/index.css`）+ shadcn-vue（Reka UI）+ `@lucide/vue` + `vue-sonner`，动效统一使用 `src/styles/index.css` 的 CSS 过渡类与 `useTabDirection.ts`。
  - 状态管理使用 Pinia 4，服务端查询/缓存/轮询使用 Pinia Colada 2（`src/queries/`）。
  - Markdown 渲染统一经 `src/utils/markdown.ts`（`marked` + `highlight.js` + `DOMPurify`）。
  - Prettier 启用 `semi: false`，**禁止**在 Vue 模板事件属性中书写多语句表达式（如 `@click="a = false; b()"`），须提取到 `<script setup>` 函数。
  - 提交前端改动前必须确保 `npm run check`（`typecheck`、`lint`、`format:check`、`test`、`build`）通过。
- **镜像加速**：保留清华 PyPI（`UV_INDEX_URL`）、`registry.npmmirror.com`、`HF_ENDPOINT=https://hf-mirror.com`、`HF_HUB_DISABLE_XET=1`。
- **Git 提交**：使用 Conventional Commits + 简体中文描述。
- **许可证**：MIT License（见 `LICENSE`）。
