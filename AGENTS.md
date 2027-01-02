# AGENTS.md

本文件为 AI 编码助手提供本仓库（v2.5 架构）的说明、常用命令、目录结构与开发约定。设计令牌与界面视觉规范请同时参阅 [DESIGN.md](DESIGN.md)。

## 项目概览

**企业 AI 知识助手 v2.5（enterprise-ai-assistant）** 是一个基于 **Python 3.12 + `uv` + FastAPI + LangChain/LangGraph 1.x + MCP + PostgreSQL 17 (`pgvector`) + Valkey 8 + Taskiq + Vue 3.5 / TypeScript 6 / Vite 8 / Tailwind CSS v4 / shadcn-vue / Tiptap v3 / CodeMirror 6 / ECharts 6** 的现代企业级 AI 知识助手与 Agent 平台。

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
├── AGENTS.md
├── DESIGN.md                     # 设计系统与界面视觉规范（Tokens、排版、布局、组件、图表）
├── README.md
├── backend/
│   ├── pyproject.toml            # uv / hatchling (src layout), ruff, pytest 配置
│   ├── uv.lock
│   ├── alembic.ini & alembic/versions/
│   │   ├── 0001_initial_schema.py
│   │   ├── 0002_platform_prompts_evals.py
│   │   ├── 0003_prototype_parity.py
│   │   ├── 0004_user_quota_columns.py
│   │   ├── 0005_evals_enhancement.py
│   │   ├── 0006_jobs_enhancement.py
│   │   ├── 0007_api_keys_enhancement.py
│   │   ├── 0008_logs_trace_enhancement.py
│   │   ├── 0009_usage_quota_enhancement.py
│   │   ├── 0010_mcp_connectors_enhancement.py
│   │   ├── 0011_knowledge_storage_enhancement.py
│   │   ├── 0012_conversation_folders_enhancement.py
│   │   ├── 0013_agents_orchestration_enhancement.py
│   │   ├── 0014_prompts_workbench_enhancement.py
│   │   ├── 0015_chat_qa_enhancement.py
│   │   └── 0016_user_profile_enhancement.py
│   ├── Dockerfile & entrypoint.sh
│   ├── src/app/
│   │   ├── main.py               # FastAPI 应用工厂与 lifespan（自动种子化默认管理员与默认企业空间）
│   │   ├── core/                 # config, database, redis, security, api_scopes, logging, exceptions, storage, permissions, telemetry
│   │   ├── models/               # SQLAlchemy 2.0 ORM (user, knowledge, chat, config, audit, platform)
│   │   ├── schemas/              # Pydantic v2 DTO
│   │   ├── services/             # auth, user, profile, knowledge, retrieval, embedding, config, mcp, memory, audit, usage_quota, artifact, prompt, folder, agent, chat, platform, api_key, eval, job, workspace
│   │   ├── agent/                # llm_factory, checkpointer, mcp_client, tools, graph (StateGraph + HITL)
│   │   ├── documents/            # parser (pymupdf4llm/docx/xlsx/csv/html/md/txt), chunker (jieba)
│   │   ├── workers/              # broker (RedisStreamBroker / InMemoryBroker), tasks
│   │   └── api/                  # deps.py + v1/{health,auth,workspaces,users,knowledge,chat,folders,artifacts,prompts,agents,agent_config,mcp,api_keys,openai_compat,jobs,evals,audit,usage}.py
│   └── tests/                    # pytest-asyncio 测试套件（SQLite + InMemoryRedis + InMemoryBroker）
├── frontend/
│   ├── .env.example              # VITE_API_PROXY_TARGET
│   ├── eslint.config.mjs         # ESLint 10
│   ├── .prettierrc.json          # Prettier 3 (semi: false)
│   ├── vitest.config.ts          # Vitest 5 + jsdom
│   ├── vite.config.ts            # Vite 8 + Tailwind CSS v4 + 代理 /api/ 与 /health
│   └── src/
│       ├── api/                  # client (Refresh 轮换队列), sse, auth/users, profile, workspaces, knowledge, documents, chat, folders, artifacts, prompts, agents, agentConfig, mcp, apiKeys, jobs, evals, audit, usage, health
│       ├── queries/              # Pinia Colada 2 查询/缓存（health, profile, workspaces, documents/kb, users, chat, folders, artifacts, prompts, agents, agentConfig, mcp, apiKeys, jobs, evals, audit, usage）
│       ├── stores/               # Pinia 4（auth 含 perspective 视角切换, preferences, chat 含新建会话/HITL 审批, theme）
│       ├── router/index.ts       # Vue Router 5（/admin 重定向至 /，旧 /admin/* 映射新路径，含 /profile）
│       ├── styles/index.css      # Tailwind CSS v4 语义 Token、动效、Markdown / CodeMirror / Tiptap 样式
│       ├── components/
│       │   ├── ui/               # shadcn-vue (Reka UI) 基础组件
│       │   ├── agents/           # agentMeta, AgentCreateTemplateDialog, AgentPromptImportDialog, AgentPlaygroundSheet, AgentDetailSheet
│       │   ├── api-keys/         # ApiKeyFormDialog, ApiKeyRotateDialog, ApiKeyDetailSheet
│       │   ├── folders/          # folderMeta, SidebarFoldersSection, SidebarConversationRow, FolderFormDialog, FolderDeleteDialog, ArchivedConversationsSheet
│       │   ├── knowledge/        # kbMeta, KnowledgeBaseFormDialog, KbMembersDialog, DocumentUploadDialog, DocumentDetailSheet, RetrieveToEvalDialog
│       │   ├── logs/             # TraceDetailSheet, AuditDetailSheet, TraceToEvalDialog, LogsCleanupDialog
│       │   ├── mcp/              # mcpMeta, McpServerFormDialog, McpServerDetailSheet, McpToolPlaygroundDialog
│       │   ├── profile/          # AvatarCropDialog, ProfileBasicTab, ProfileSecurityTab, ProfileAiMemoryTab, ProfileUsageAssetsTab
│       │   ├── prompts/          # promptMeta, PromptCreateDialog, PromptSettingsDialog, PromptOptimizeSheet, PromptDetailSheet, PromptToEvalDialog
│       │   ├── usage/            # WorkspaceQuotaDialog, DepartmentQuotaDialog, QuotaQuickEditDialog, ModelPricingDialog, CostRecalculateDialog
│       │   ├── charts/           # BaseEChart.vue (ECharts 6 单色系双主题封装)
│       │   ├── chat/             # chatMeta, ChatInput, ChatMessageItem, ChatPromptPickerDialog, ChatCitationSheet, ChatContextDrawer, ChatToEvalDialog, ChatCanvasPanel
│       │   ├── editors/          # CanvasTiptapEditor.vue (Tiptap v3), PromptCodeMirror.vue (CM6)
│       │   ├── common/           # BrandIcon, ConfigTooltip, ConfirmDialog, PermissionSelector, ProfileEditor
│       │   └── layout/           # WorkspaceLayout.vue, CommandPalette.vue, ApiDocsDrawer.vue, ThemeToggle.vue
│       ├── utils/                # avatar, csv, format, markdown (marked+highlight.js+DOMPurify), password
│       └── views/                # LoginView, ChatView, ProfileView, PromptsHubView, PromptStudioView, AgentBuilderView, DocumentsView, AdminMcpView, UsageAnalyticsView, LogsTraceView, ApiKeysView, BatchesView, AdminUsers, EvaluationsView, SettingsView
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
npm run format   # 修改代码后先格式化
npm run check    # typecheck && lint && format:check && test && build

# Docker Compose 语法检查
JWT_SECRET_KEY=dummy-check docker compose config --quiet
```

## 核心约定

- **数据库迁移**：所有 Schema 变更必须通过 `backend/alembic/versions/` 管理（当前链条 `0001_initial_schema` → `0002_platform_prompts_evals` → `0003_prototype_parity` → `0004_user_quota_columns` → `0005_evals_enhancement` → `0006_jobs_enhancement` → `0007_api_keys_enhancement` → `0008_logs_trace_enhancement` → `0009_usage_quota_enhancement` → `0010_mcp_connectors_enhancement` → `0011_kb_storage_enhancement` → `0012_folders_enhancement` → `0013_agents_enhancement` → `0014_prompts_enhancement` → `0015_chat_qa_enhancement` → `0016_user_profile_enhancement`）；`core/database.py` 使用可移植类型 `JSONBType`、`TSVectorType`、`VectorType`，确保生产走 PostgreSQL 原生类型，测试走 SQLite。
- **动态维度 `pgvector` 安全**：拼接表达式索引与 `vector({D})` cast 前，必须校验 `1 <= int(dim) <= 4000`；`SET LOCAL hnsw.iterative_scan` 必须包在 savepoint (`db.begin_nested()`) 中。
- **安全与密钥**：
  - 密码使用 `pwdlib[argon2]`（Argon2id）；API Key 明文仅签发时返回一次，数据库仅存 SHA-256 摘要（支持在受保护端点作为 Bearer Token 鉴权）。
  - 数据库 API Key 与 MCP Headers 经 Fernet 加密存储、API 返回经 `mask_secret()` 脱敏；保存含掩码字符 `•` 的字段必须保留原有密钥。
- **配置热同步**：修改/重置 `system_configs` 必须经 `config_service` 广播 Valkey Pub/Sub `config:invalidated`。
- **认证与 RBAC**：Access Token (30m) + Refresh Token (7d) 轮换，单点登录冲突（受默认 `Workspace.sso_conflict_enabled` 控制）返回 `409 SESSION_CONFLICT`，被踢出返回 `401 SESSION_REVOKED`。前端统一使用 `api/client.ts` 的 `apiClient`（`baseURL: '/api/v1'`）；SSE 流统一经 `api/sse.ts` 处理（支持 GET/POST 与一次 401 自动续期重试）；`stores/auth.ts` 兼容 `documents.*` ↔ `knowledge.*` 双向权限别名，并提供仅影响导航展示的 `previewMemberMode` / `effectiveIsAdmin` 视角切换（路由守卫仍基于真实权限）。
- **无演示数据污染**：仓库默认启动仅初始化默认超级管理员与单个默认企业空间（`默认企业空间` / `ws-default`），禁止在前端视图或表单中硬编码 Mock 数组或预填演示密码。
- **文件与路径安全**：所有文件访问必须通过 `core/storage.py` 的 `resolve_path()` 校验，且头像 URL 仅允许 `/api/files/avatars/` 或 `http(s)://`。
- **前端工程约定**：
  - 界面设计、色彩与间距严格遵循 [DESIGN.md](DESIGN.md)；使用 `@/` 别名指向 `frontend/src/`。
  - UI 基于 Tailwind CSS v4（`src/styles/index.css`）+ shadcn-vue（Reka UI）+ `@lucide/vue` + `vue-sonner`。
  - `vite.config.ts` 中后端代理键必须保持 `'/api/'`（带尾部斜杠），避免拦截 SPA 路由 `/api-keys`。
  - `ChatView.vue` 的 `<SplitterGroup>` 必须绑定 `:key="canvasOpen ? (canvasExpanded ? 'max' : 'split') : 'chat'"`，确保画布打开时立即应用 `46 / 54` 分栏比例。
  - `ConfirmDialog.vue` 确认按钮使用 `<Button>` 而非 `<AlertDialogAction>`，避免触发 `DialogClose` 的 `cancel` 竞态清空目标状态。
  - 状态管理使用 Pinia 4，服务端查询/缓存/轮询使用 Pinia Colada 2（`src/queries/`）。
  - Markdown 渲染统一经 `src/utils/markdown.ts`（`marked` + `highlight.js` + `DOMPurify`）。
  - Prettier 启用 `semi: false`，**禁止**在 Vue 模板事件属性中书写多语句表达式（如 `@click="a = false; b()"`），须提取到 `<script setup>` 函数。
  - 提交前端改动前必须确保 `npm run check`（`typecheck`、`lint`、`format:check`、`test`、`build`）通过。
- **镜像加速**：保留清华 PyPI（`UV_INDEX_URL`）、`registry.npmmirror.com`、`HF_ENDPOINT=https://hf-mirror.com`、`HF_HUB_DISABLE_XET=1`。
- **Git 提交**：使用 Conventional Commits + 简体中文描述。
- **许可证**：MIT License（见 `LICENSE`）。
