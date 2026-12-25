# 企业 AI 知识助手 v2.5

> **基于 Python 3.12 + `uv` + FastAPI + LangChain/LangGraph 1.x + MCP + PostgreSQL 17 (`pgvector`) + Valkey 8 + Taskiq + Vue 3.5 / TypeScript 6 / Vite 8 / Tailwind CSS v4 / shadcn-vue 的现代企业级 AI 知识助手与 Agent 平台。**

---

## 核心特性

- **统一工作台外壳（Unified Workspace Shell）** — 左侧 `252px / 60px` 可折叠导航栏按 `Create / Folders / Manage / Optimize` 四组组织，顶部集成工作空间切换器、面包屑、`⌘K` 全局命令面板、`管理员视角 / 成员视角` 切换、`API Docs` 接入抽屉、深浅主题切换与个人资料菜单；底部实时显示月度 Token 配额进度条与 PostgreSQL / Valkey / Taskiq 健康指示点。
- **双栏协作问答与 Tiptap v3 文档画布** — 基于 `SplitterGroup` 的 `46% / 54%` 分栏工作区，支持 Markdown 流式渲染（`marked` + `highlight.js` + `DOMPurify`）、`Agent 模式 / 纯 RAG 模式` 切换、多知识库范围筛选、引用切片侧滑抽屉、持久化 **HITL（Human-in-the-Loop）人工审批卡片**（以及 LangGraph 运行时审批中断/恢复），并可将回复一键转入右侧 Tiptap v3 文档画布编辑、保存版本快照、回滚、导出 Markdown / HTML / DOCX 或直接归档入知识库。
- **提示词工程（Prompt Hub & Studio）** — 模板卡片中心支持 AI 一键生成与模板管理；Studio 集成 **CodeMirror 6** 编辑器（`{{variable}}` 胶囊高亮与自动补全）、`Temperature` 调节、优化建议抽屉（Diff 预览与一键应用）、版本发布，以及单模型调试与 **双模型 SSE 并行对比（Compare）**。
- **智能体编排（Agent Builder）** — 4/8 分栏配置界面，支持多智能体 CRUD、主模型与提示词编辑、检索参数（Top-K、向量权重 α / BM25 权重、Rerank 开关）以及工具级启停与 HITL 审批开关。
- **多知识库存储与混合检索 Playground** — 支持公开 / 部门 / 私有 / 受限知识库隔离、ACL 授权、多格式文档解析（PDF `pymupdf4llm` / DOCX / XLSX / CSV / HTML / MD / TXT）、上传进度与失败重试，并内置实时召回测试 Playground（展示 `RRF`、`Vec`、`BM25` 分项得分与命中切片）；底层基于 PostgreSQL 17 + `pgvector` 动态维度 HNSW 索引与 `jieba` + `tsvector` GIN 单条 SQL CTE RRF 融合。
- **MCP 连接器与工具级 HITL** — 支持远程 MCP Server（`streamable_http` / `sse`）CRUD、Fernet 加密 Headers 脱敏、连通性实时探测（含延迟 `latency_ms` 与工具自动发现）以及逐工具 HITL 审批拦截开关。
- **用量监控、追踪瀑布图与审计日志** — 基于 **ECharts 6** 的单色系双主题可视化看板（`近 7 天 / 近 14 天` 切换、4 项 KPI、Token 趋势图、模型用量环图、TTFT 与 P95 延迟图、成员调用明细）；运行追踪页支持按摘要/模型/成员检索并展开多阶段 Span 调用链瀑布图，配套系统操作审计日志。
- **API 密钥、异步任务、RBAC 成员与评测中心** — 支持 SHA-256 摘要存储的外部 API Key 签发（仅创建时展示一次明文）、作用域管控与吊销；Taskiq 异步任务队列状态筛选、进度条、日志抽屉与失败重试；基于 Argon2id + JWT（30m Access / 7d Refresh 轮换）+ Valkey 单点登录互斥（`409 SESSION_CONFLICT`）的 RBAC 成员管理；黄金评测集与五维能力雷达 A/B 回归评测。
- **系统设置与端点热同步** — 工作空间安全治理策略（单点登录互斥、Fernet 脱敏、强制 HITL 拦截、月度 Token 配额上限）、LLM / Embedding 模型端点配置（Valkey Pub/Sub `config:invalidated` 跨 Worker 热同步）以及 2×2 基础设施健康状态卡片。

---

## 技术栈

| 层级 | 技术选型 |
|------|----------|
| **运行时与包管理** | Python 3.12+, `uv`, Ruff, Pytest |
| **Web 框架** | FastAPI, Pydantic v2, pydantic-settings, Uvicorn, sse-starlette |
| **数据库与向量检索** | PostgreSQL 17 (`pgvector/pgvector:pg17`), SQLAlchemy 2.0 Async, `psycopg[binary,pool]` v3, Alembic (`0001`–`0003`), `jieba` + `tsvector` GIN + RRF |
| **AI / Agent 编排** | LangChain 1.x (`init_chat_model`), LangGraph 1.x (`StateGraph`, `AsyncPostgresSaver`, `interrupt/Command`), `langchain-mcp-adapters`, FastEmbed |
| **异步任务与缓存** | Taskiq (`RedisStreamBroker`), Valkey 8 (`redis.asyncio`) |
| **安全与可观测** | `pwdlib[argon2]`, PyJWT (Access/Refresh), SHA-256 API Key, `cryptography` (Fernet), `structlog`, OpenTelemetry |
| **搜索引擎** | SearXNG（自托管元搜索引擎） |
| **前端核心** | Vue 3.5, TypeScript 6, Vite 8, Pinia 4, Pinia Colada 2, Vue Router 5, Axios |
| **UI 与富交互** | Tailwind CSS v4, shadcn-vue (Reka UI), `@lucide/vue`, `vue-sonner`, Tiptap v3, CodeMirror 6, ECharts 6 (`vue-echarts`), `marked` + `highlight.js` + `DOMPurify`, `mammoth` |
| **前端工程化** | ESLint 10, Prettier 3, Vitest 5 (`@vue/test-utils` + `jsdom`), GitHub Actions CI |
| **部署** | Docker Compose（6 个服务：`postgres` / `redis` / `searxng` / `backend` / `worker` / `frontend`） |

---

## 相关文档

- 设计系统规范：[DESIGN.md](DESIGN.md)（色彩 Token、排印、布局、组件、Tiptap/CodeMirror/ECharts 规范）
- AI 协作与仓库约定：[AGENTS.md](AGENTS.md)（完整目录结构、验证命令、架构与工程规范）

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

共注册 16 个路由模块：

| 模块 | 前缀 | 说明 |
|------|------|------|
| **健康检查** | `/health`, `/api/v1/health` | 检测 PostgreSQL/pgvector、Valkey、Taskiq Worker、SearXNG、LLM、Embedding |
| **认证与个人资料** | `/api/v1/auth/*` | 登录/强登/Refresh 轮换/登出、个人资料、头像上传、管理员权限 |
| **工作空间与策略** | `/api/v1/workspaces/*` | 工作空间列表、活跃空间切换、月度 Token 配额聚合与安全治理策略 |
| **用户与记忆管理** | `/api/v1/users/*` | 成员 CRUD（含部门与 30 日 Token 汇总）、批量导入、记忆数据管理 |
| **知识库与混合检索** | `/api/v1/knowledge/*` | 多知识库 CRUD/ACL、异步文档上传/SSE 进度/重试/预览、`retrieve-test`（含 `vector_score` / `bm25_score`） |
| **对话与 HITL** | `/api/v1/chat/*` | 流式 SSE 对话（无 LLM Key 时支持关键词召回回退）、新建会话/画布、持久化 HITL 审批（`/messages/{id}/hitl`）、LangGraph 审批恢复（`/conversations/{id}/resume`） |
| **对话文件夹** | `/api/v1/folders/*` | 侧栏对话文件夹 CRUD 与会话归类 |
| **文档画布（Artifacts）** | `/api/v1/artifacts/*` | Tiptap 文档画布 CRUD、版本快照保存与回滚、导出 MD/HTML/DOCX、存入知识库 |
| **提示词工程** | `/api/v1/prompts/*` | Prompt 模板 CRUD、AI 生成/优化建议、版本发布、Playground / 双模型 Compare SSE 流 |
| **智能体档案** | `/api/v1/agents/*` | Agent Profile CRUD（模型、温度、Top-K、向量权重、Rerank、工具与 HITL 列表） |
| **系统与嵌入配置** | `/api/v1/agent/config/*` | 全局 LLM / Embedding 分区配置（Fernet 加密）、拉取模型、FastEmbed SSE 下载与重索引 |
| **MCP 工具服务** | `/api/v1/mcp/servers/*` | 远程 MCP Server CRUD、逐工具 `hitl_tools` 配置、连通性探测与延迟测量 |
| **API 密钥** | `/api/v1/api-keys/*` | SHA-256 摘要外部调用密钥签发、作用域管理与吊销 |
| **异步任务** | `/api/v1/jobs/*` | Taskiq 异步任务查询、日志查看与失败重试 |
| **评测中心** | `/api/v1/evals/*` | 黄金评测集 CRUD、A/B 评测运行与五维雷达结果 |
| **审计与用量监控** | `/api/v1/audit/*` | 总览统计、Token/延迟趋势与成员明细（`/usage/stats`）、调用链追踪瀑布图（`/traces`）、操作审计日志（`/logs`） |

---

## 许可

本项目采用 [MIT License](LICENSE) 许可。
