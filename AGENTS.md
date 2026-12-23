# AGENTS.md

本文件为 AI 编码助手提供本仓库的架构说明、常用命令与开发约定。

## 项目概览

**企业 AI 知识助手（enterprise-ai-assistant）** 是一个全栈企业知识库智能问答 Agent，核心能力包括 JWT 认证与细粒度权限、Redis 单点会话冲突检测、文档上传与 Milvus RAG、LangChain 1.0 `create_agent()` 工具调用 Agent、PostgreSQL 长短期记忆、本地 FastEmbed 嵌入模型管理与 SSE 流式对话。

### 技术栈

- **后端**：Python 3.11+、FastAPI、Gunicorn + UvicornWorker（4 workers，`--preload`，端口 `8000`）
- **Agent / LLM**：LangChain（`create_agent()`）、LangGraph、`langchain-openai`（`ChatOpenAI` 兼容 OpenAI / DeepSeek / Anthropic / OpenRouter 等）、LiteLLM
- **向量库 / 嵌入**：Milvus 2.5（`langchain-milvus` / `pymilvus`）、FastEmbed（本地 ONNX 模型）或 OpenAI 兼容嵌入 API
- **数据库 / 缓存**：PostgreSQL 16 + pgvector（SQLAlchemy 2.0 async + `asyncpg`）、Redis（Valkey 8）
- **搜索**：SearXNG（自托管元搜索引擎）
- **前端**：Vue 3.5 + TypeScript 6（`~6.0.3`）+ Vite 8（Rolldown）+ Pinia 4 + Pinia Colada 2（`@pinia/colada`）+ Vue Router 5 + Tailwind CSS v4（`@tailwindcss/vite` + CSS 变量）+ shadcn-vue（Reka UI，含 `TabsIndicator`）+ `@vueuse/core` + `@lucide/vue` + `vue-sonner` + Axios + `marked` + `highlight.js` + `DOMPurify` + `mammoth`；工程化使用 ESLint 10 + Prettier + Vitest 5 + `@vue/test-utils` + `jsdom`
- **部署**：Docker Compose（6 个服务）、Nginx（端口 `80`，托管静态资源并反代 `/api/` 与 `/health`）

### Docker Compose 服务

| 服务 | 容器内/映射端口 | 说明 |
|------|----------------|------|
| `postgres` | `5432`（仅 `ai-net` 内部） | PostgreSQL 16 + pgvector |
| `redis` | `6379`（仅 `ai-net` 内部） | Valkey 8，Token 与在线状态 |
| `searxng` | `8080:8080` | 自托管元搜索 |
| `milvus` | `19530:19530`, `9091:9091` | Milvus 2.5 standalone |
| `backend` | `8000:8000` | FastAPI + Gunicorn |
| `frontend` | `80:80` | Nginx 托管 Vue SPA，反代 `/api/`（关闭缓冲支持 SSE，`proxy_read_timeout 300s`）与 `/health` |

## 目录结构

```text
enterprise-ai-assistant/
├── backend/
│   ├── Dockerfile                 # python:3.11-slim，清华 PyPI 镜像，构建期预置 BAAI/bge-small-en-v1.5，4 Gunicorn workers
│   ├── requirements.txt
│   ├── list_all.py                # 排查 Milvus 集合内容的临时脚本
│   └── app/
│       ├── main.py                # FastAPI 入口与 lifespan（init_db、init_admin、头像静态挂载、启动重索引、关闭连接）
│       ├── config.py              # pydantic_settings 环境变量；在导入 hf 前预设 HF_HUB_DISABLE_PROGRESS_BARS/XET=1
│       ├── database.py            # SQLAlchemy 2.0 async 引擎、UserModel/AgentConfig 表及 init_db 幂等 SQL 迁移
│       ├── auth.py                # JWT(HS256/24h)、密码哈希与策略、角色与权限常量、init_admin
│       ├── redis_client.py        # Redis token:<uid> 与 online:<uid> CRUD
│       ├── memory.py              # MemoryFact / ConversationSummary / Conversation / ConversationHistory
│       ├── models.py              # 共享 Pydantic 请求/响应模型
│       ├── agent/
│       │   ├── graph.py           # create_agent()、stream_agent/stream_rag、run_agent/run_rag、30s 配置缓存
│       │   ├── runtime_config.py  # 合并 env 默认与 DB agent_config 覆盖（独立 NullPool 引擎供工作线程使用）
│       │   └── tools.py           # knowledge_search / web_search / summarize / get_current_time
│       ├── documents/
│       │   ├── processor.py       # 解析 .txt/.md/.pdf/.docx/.csv 并分块
│       │   └── registry.py        # 文档元数据与分块持久化至 {UPLOAD_DIR}/registry.json
│       ├── vector/
│       │   ├── embeddings.py      # local/ 走 FastEmbedEmbeddings，其余走 OpenAIEmbeddings
│       │   ├── model_downloader.py# FastEmbed 本地模型清单、缓存检测/删除与双钩子字节级进度下载
│       │   └── store.py           # Milvus 封装、维度不匹配自动重建重索引、_guarded() 失败重建重试
│       └── routes/
│           ├── health.py          # GET /health（检测 Milvus、Redis、SearXNG、LLM 配置）
│           ├── auth.py            # /api/auth/* 登录/强登/注册/用户/权限/个人资料/头像/用户数据管理
│           ├── chat.py            # /api/chat/* SSE 流式与非流式聊天、标题生成、引导问题、历史与搜索
│           ├── documents.py       # /api/documents/* 上传/批量上传/列表/详情/下载/删除
│           └── agent_config.py    # /api/agent/config/* 配置 CRUD、重置、模型拉取、本地嵌入准备/应用/删除
├── frontend/
│   ├── Dockerfile                 # node:22-alpine 构建（npmmirror + npm ci），nginx:alpine 托管
│   ├── nginx.conf                 # SPA fallback、/api/ SSE 代理、/health 代理、client_max_body_size 500M
│   ├── .env.example               # 开发代理目标（VITE_API_PROXY_TARGET=http://localhost:8000）
│   ├── package.json               # dev / build / preview / typecheck / lint / format / test / check
│   ├── vite.config.ts             # 端口 5173，@ 别名，@tailwindcss/vite，dev-only vueDevTools，代理 /api 与 /health
│   ├── vitest.config.ts           # Vitest 5 + jsdom 环境配置
│   ├── eslint.config.mjs          # ESLint 10 Flat Config（Vue + TypeScript + Prettier）
│   ├── .prettierrc.json           # Prettier 配置（semi: false 等）
│   ├── tsconfig.json              # Solution-style refs（app + node，省略 TS 6 已弃用的 baseUrl）
│   ├── tsconfig.app.json / tsconfig.node.json
│   ├── components.json            # shadcn-vue 配置
│   └── src/
│       ├── main.ts                # 注册 Pinia 4、PiniaColada 2、Router 5、vue-sonner 样式
│       ├── App.vue                # TooltipProvider、Toaster、stale-session 弹窗、退出与路由过渡
│       ├── styles/index.css       # Tailwind v4 @theme inline、统一 CSS 过渡系统、highlight.js 明暗主题
│       ├── lib/utils.ts           # shadcn-vue cn() 工具
│       ├── router/index.ts        # Vue Router 5 路由与按权限守卫（含 404 兜底）
│       ├── api/                   # client.ts、sse.ts、chat.ts、documents.ts、users.ts、agentConfig.ts、health.ts
│       ├── queries/               # Pinia Colada 查询（health、documents、users、agentConfig、chat）
│       ├── composables/           # useAgentConfig.ts、useTabDirection.ts（+ __tests__/）
│       ├── stores/                # auth.ts、chat.ts、theme.ts + __tests__/
│       ├── types/index.ts         # Message、AgentStep、SSEEvent 等共享类型
│       ├── utils/                 # avatar.ts、markdown.ts、csv.ts、format.ts、password.ts + __tests__/
│       ├── components/            # ui/（26 组 130 文件）、admin/{users,agent}/、agent/、chat/（含 __tests__/）、common/、documents/、layout/
│       └── views/                 # LoginView、ChatView、AdminLayout、AdminDashboard、AdminAgentConfig、AdminUsers、DocumentsView
├── .github/workflows/
│   └── frontend-ci.yml            # GitHub Actions 前端质量门禁（Node 22 + npm run typecheck/lint/format:check/test/build）
├── .editorconfig                  # 仓库统一缩进、编码与换行符
├── searxng/
│   └── settings.yml.example       # SearXNG 示例配置（运行时需复制为 settings.yml，已 gitignore）
├── docker-compose.yml
├── .env.example
├── LICENSE                        # MIT License
└── README.md
```

## 常用命令

### 初始化配置

```bash
cp .env.example .env
cp searxng/settings.yml.example searxng/settings.yml
# 必须替换 searxng/settings.yml 中的 secret_key，并在 .env 中设置 JWT_SECRET_KEY 与 LLM_API_KEY
```

### Docker 部署与健康检查

```bash
docker-compose up -d --build
docker-compose ps
curl http://localhost:8000/health
```

### 前端本地开发与构建（在 `frontend/` 下）

要求 Node.js 22+：

```bash
cp .env.example .env   # 按需修改 VITE_API_PROXY_TARGET（默认 http://localhost:8000）
npm ci                 # 或 npm install
npm run dev            # 启动 Vite 8 开发服务器（5173），代理 /api 与 /health
npm run typecheck      # vue-tsc -p tsconfig.app.json --noEmit && vue-tsc -p tsconfig.node.json --noEmit
npm run lint           # ESLint 10 检查（npm run lint:fix 自动修复）
npm run format:check   # Prettier 检查（npm run format 自动格式化）
npm run test           # Vitest 5 单测/组件测试（jsdom；npm run test:watch 监听）
npm run build          # Vite 8 生产构建
npm run check          # 完整质量门禁：typecheck && lint && format:check && test && build
```

### 后端本地运行（在 `backend/` 下）

需要 `JWT_SECRET_KEY` 已设置且依赖服务（PostgreSQL / Redis / Milvus / SearXNG）可达：

```bash
uvicorn app.main:app --reload --port 8000
```

### 验证与测试现状

- **前端**：已建立完整工程化门禁与测试套件（ESLint 10、Prettier 3、Vitest 5 + `@vue/test-utils` + `jsdom`、`.editorconfig`、`frontend/.env.example`），并配置 GitHub Actions CI（[`.github/workflows/frontend-ci.yml`](.github/workflows/frontend-ci.yml)，在 `frontend/**` 变动时执行 `typecheck`、`lint`、`format:check`、`test`、`build`）。提交前端改动前必须确保 `npm run check` 通过。
- **后端**：当前仍无自动化测试套件或 CI 工作流。`.gitignore` 会忽略 `backend/check_*.py`、`backend/test_*.py`、`backend/verify_*.py`。提交后端改动前建议执行 `python -m py_compile <修改的 .py 文件>` 或在 Docker 环境中验证启动与对应接口。

## 核心约定与注意事项

### 安全与密钥

- 严禁提交 `.env`、`searxng/settings.yml` 或任何真实密钥。
- `backend/app/auth.py` 在模块导入时强制要求 `JWT_SECRET_KEY`，缺失会直接抛出 `RuntimeError`。
- 密码哈希使用独立的固定 `PASSWORD_SALT`（刻意与 `JWT_SECRET_KEY` 解耦）；密码策略要求 8–128 位且包含大小写字母、数字和特殊字符；工号校验正则为 `^(EMP|ADM)-\d{6}$`。
- 内置超级管理员初始账号为 `admin` / 工号 `ADM-000001` / 密码 `Admin@123`，由 `init_admin()` 幂等创建与归一化。
- 文件访问必须防止路径遍历（参照 `backend/app/routes/documents.py` 中的 `_safe_path`）。头像 URL 仅允许 `/api/files/avatars/` 或 `http(s)://`，且前端输入框不得预填内部上传路径（使用 `frontend/src/utils/avatar.ts`）。
- API 返回 `llm_api_key` / `embedding_api_key` 须经 `_mask_api_key` 脱敏，保存时若值包含掩码字符（`•`）必须保留已有密钥。对外错误响应避免暴露内部堆栈与路径。

### 多 Worker、事件循环与阻塞操作

- 生产镜像使用 Gunicorn 4 个 worker（`--preload`）。`graph.py` 的 `_effective_config`（30s TTL）和 `store.py` 的 `_vector_store` 均为**进程级缓存**，并非跨 worker 共享；涉及向量库重建时须保持 `_guarded()` 失败重建重试逻辑。
- 异步接口中的阻塞操作（文档解析、向量化、Milvus 操作、同步 LLM 调用、模型下载）必须通过 `asyncio.to_thread` 或 `loop.run_in_executor` 卸载到线程池。
- 从工作线程或新建事件循环读取运行时配置时，必须使用 `backend/app/agent/runtime_config.py` 中基于 `NullPool` 的独立引擎（`get_effective_config_sync()`），禁止复用主事件循环的 SQLAlchemy `engine` 连接池，以免引发 `asyncpg` 跨 loop 错误。

### 运行时配置与嵌入模型

- 智能体配置保存在 PostgreSQL `agent_config` 表中，修改或重置后必须调用 `invalidate_effective_config()`。
- 本地嵌入模型统一使用 `local/` 前缀，缓存目录固定为 `/root/.cache/fastembed`（避免 Docker Desktop 污染 `HOME`）；下载流程硬设 `HF_HUB_DISABLE_XET=1`，失败时自动回退至 `https://huggingface.co`。
- 环境变量默认值注意差异：`backend/Dockerfile` 构建期预置 `BAAI/bge-small-en-v1.5`，`README.md` 示例为 `local/BAAI/bge-small-en-v1.5`，而 `config.py`、`.env.example` 与 `docker-compose.yml` 当前默认 `EMBEDDING_MODEL=text-embedding-3-small`。

### 权限、SSE 与数据结构

- 角色层级：`employee` < `admin` < `super_admin`。细粒度权限常量集中在 `backend/app/auth.py`（`ALL_PERMISSIONS`、`PERM_GROUPS`、`PERM_CHILDREN`，兼容旧版 `users.manage` / `documents.manage`）；新增权限时须同步更新后端路由校验与前端 `stores/auth.ts`。
- SSE 接口（`/api/chat/stream`、`/api/agent/config/embedding/prepare`、`/api/agent/config/embedding/apply`）统一使用 `data: <JSON>\n\n` 格式。修改聊天 SSE 事件结构时须同步 `backend/app/agent/graph.py`、`backend/app/routes/chat.py`、`frontend/src/types/index.ts` 与 `frontend/src/stores/chat.ts`。
- 调试面板依赖 `stream_agent` 从 `stream_mode=["messages", "updates"], version="v2"` 的 `updates` 流中按 `tool_call_id` 去重发射的 `llm_call` 与 `tool_execution` 步骤，改动时不要破坏去重和参数关联。
- Milvus 文档分块元数据须保持 `source`、`doc_id`、`chunk_index`、`file_hash`、`uploaded_at` 一致（涉及 `routes/documents.py`、`vector/store.py` 和 `routes/agent_config.py` 三处）。
- 长期记忆 `MemoryFact` 会做文本规范化去重并限制每用户最多 `FACT_MAX_PER_USER = 200` 条；对话摘要按 `conv_id` 隔离。

### 数据库迁移

- 新增表或列时，须同步更新 `backend/app/database.py`（或 `backend/app/memory.py`）的 ORM 定义以及 `init_db()` 中的幂等 SQL `migrations`（生产为 PostgreSQL 语法，包裹在 `try/except` 中）。

### 前端约定

- 使用 `@/` 路径别名指向 `frontend/src/`。
- 样式采用 Tailwind CSS v4（CSS-first `@theme inline`、`src/styles/index.css`）与语义 CSS 变量（`bg-background`、`text-foreground`、`bg-card`、`border-border` 等），`dark` 类切换深色模式；基础 UI 组件统一使用 `src/components/ui/`（shadcn-vue / Reka UI，含 `TabsIndicator` 滑块）与 `@lucide/vue` 图标，动效与过渡统一使用 `src/styles/index.css` 的 CSS 过渡类（`fade` / `page` / `panel-fade` / `tab-forward` / `tab-backward` / `slide-down` / `scale-fade` / `drawer-right`）及 `src/composables/useTabDirection.ts`，消息提示使用 `vue-sonner`。所有 UI 改动须兼顾浅色/深色主题和桌面/移动端响应式布局。
- 状态与数据请求：全局客户端状态使用 Pinia 4，服务端缓存/轮询查询使用 Pinia Colada 2（`src/queries/`）。
- 面向用户的界面文案与提示使用简体中文。
- Markdown 渲染统一经 `src/utils/markdown.ts`（`marked` + `highlight.js` + `DOMPurify`），避免未消毒 HTML 与内联事件处理器。
- 普通 API 请求统一通过 `frontend/src/api/client.ts` 的 `apiClient`，以复用 Bearer Token 注入、401 `auth-expired` 与 `stale-session`（跨设备踢出）拦截逻辑；SSE 流式请求统一通过 `frontend/src/api/sse.ts` 处理 `fetch` + `ReadableStream` 与 `dispatchStaleSession()`。
- Prettier 启用 `semi: false`，**禁止**在 Vue 模板事件属性中书写多语句表达式（如 `@click="a = false; b()"`），须提取到 `<script setup>` 函数，否则 `@vue/compiler-core` 构建会报解析错误。

### 镜像加速与已知实现细节

- `backend/Dockerfile` 使用清华 PyPI 镜像，`frontend/Dockerfile` 使用 `registry.npmmirror.com`，`HF_ENDPOINT` 默认 `https://hf-mirror.com`；无明确要求不要移除。
- **已知差异（改动相关模块时留意）**：
  - `backend/app/agent/tools.py` 中的 `SummarizeTool` 与 `backend/app/routes/chat.py` 中的 `_post_stream_tasks` 当前直接使用 `settings.llm_*` 而非 `get_effective_config()`，且 `chat_stream` / `chat_simple` 仍直接校验 `settings.llm_api_key`。
  - `backend/app/routes/agent_config.py` 中 `embedding_prepare` 的前缀校验失败分支引用了未定义的 `_sse_events`（模块内辅助函数为 `_sses`）。

## 提交与文档规范

- Git 提交使用 Conventional Commits + 简体中文描述，例如：`feat(embedding): ...`、`fix(vector): ...`、`docs: ...`、`build: ...`、`chore: ...`。
- 修改核心功能、API 端点、环境变量或默认账号/行为时，同步更新 `README.md`。
- 本项目使用 **MIT License** 许可证（见 `LICENSE`），允许自由使用、修改与分发，需保留版权声明与许可声明。
