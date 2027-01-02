# DESIGN.md — 企业 AI 知识助手 v2.5 设计系统规范

本规范定义 **企业 AI 知识助手 v2.5** 的视觉语言、语义色彩 Token、排印系统、布局架构、核心组件及富交互模块（Tiptap v3、CodeMirror 6、ECharts 6）的设计准则。所有 Token 值与 [index.css](frontend/src/styles/index.css) 保持严格一致。

---

## 1. 设计理念与美学基准

融合 **Editorial Paper（编辑纸张阅读感）** 与 **Modern Developer Platform（低噪开发者控制台）** 的双重气质：

- **中性单色优先**：主界面以高对比黑/白/暖灰为骨架，不依赖大面积高饱和品牌色；让内容、引用切片、表格数据与代码本身成为视觉中心。
- **克制层次感**：优先通过微弱的背景层级（`surface-canvas` / `surface-subtle` / `card` / `surface-pill`）与 `1px` 低对比边框区分区域，避免厚重阴影。
- **语义色仅表达状态**：仅在运行状态、配额/健康指示灯、HITL 审批警告、正向提升徽章与危险操作中使用 `emerald` / `amber` / `sky` / `destructive` 等语义色。
- **双主题等质**：浅色（纸感纯净）与深色（暖炭低眩光）均通过 CSS 变量自动切换，ECharts 图表调色板同步响应主题状态。

---

## 2. 色彩系统（Semantic Tokens）

定义于 `frontend/src/styles/index.css`（Tailwind CSS v4 `@theme inline` 映射到语义工具类）。

### 2.1 表面与文字令牌

| Token | 浅色模式 (`:root`) | 深色模式 (`.dark`) | 用途 |
|-------|--------------------|--------------------|------|
| `--background` | `#ffffff` | `#111110` | 主工作区画布背景 |
| `--foreground` | `#171717` | `#f4f4f2` | 主标题、正文、高对比图标 |
| `--card` | `#ffffff` | `#171716` | 卡片、数据表、编辑器容器 |
| `--card-foreground` | `#171717` | `#f4f4f2` | 卡片内文字 |
| `--popover` | `#ffffff` | `#1b1b19` | 下拉菜单、Popover、Tooltip |
| `--popover-foreground` | `#171717` | `#f4f4f2` | 浮层内文字 |
| `--primary` | `#141413` | `#f5f5f3` | 主按钮、选中态指示、品牌标 |
| `--primary-foreground` | `#ffffff` | `#141413` | 主按钮文字 |
| `--secondary` | `#f3f3f1` | `#1f1f1d` | 次要背景、激活态胶囊 |
| `--muted` | `#f3f3f1` | `#1f1f1d` | 弱化背景、占位块、禁用底 |
| `--muted-foreground` | `#6f6f6b` | `#9a9a94` | 次要说明、表头、时间戳、图标 |
| `--accent` | `#ecece9` | `#262624` | Hover 态、当前导航项背景 |
| `--destructive` | `#dc2626` | `#ef4444` | 删除/吊销/失败态/停止生成 |
| `--border` | `#e8e8e5` | `#282826` | 全局 `1px` 分割线与卡片描边 |
| `--input` | `#e5e5e2` | `#2c2c29` | 输入框描边 |
| `--ring` | `#171717` | `#d4d4d0` | 键盘焦点环 |
| `--radius` | `0.75rem` | `0.75rem` | 基础圆角基准（`12px`） |

### 2.2 专属架构表面令牌

| Token | 浅色模式 | 深色模式 | 典型场景 |
|-------|----------|----------|----------|
| `--sidebar` | `#f8f8f7` | `#161615` | 左侧导航栏底色（与主画布形成轻阶梯） |
| `--sidebar-accent` | `#ebebe8` | `#242422` | 侧栏悬停/激活底色 |
| `--sidebar-border` | `#eaeae7` | `#242422` | 侧栏分割线 |
| `--surface-canvas` | `#f4f4f2` | `#0c0c0b` | 右侧 Tiptap 画布外围底板、Studio 运行对比区 |
| `--surface-pill` | `#efefed` | `#1f1f1d` | 新建对话按钮、聊天输入器、用户消息气泡、引用/版本角标 |
| `--surface-subtle` | `#fafaf9` | `#141413` | 表头底色、Hero 面板、卡片内次级信息块、搜索胶囊 |

### 2.3 语义状态色约定

- **成功 / 在线 / 已就绪 / 生效中 / 候选提升**：`emerald-500` 圆点；徽章 `bg-emerald-500/10 text-emerald-700 dark:text-emerald-400`。
- **警告 / 待审批（HITL）/ 向量化中 / 排队中**：`amber-500` 圆点；HITL 卡片 `border-amber-500/35 bg-amber-500/5`；状态徽章 `bg-amber-500/15 text-amber-700 dark:text-amber-300`。
- **运行中（批处理任务）**：`bg-sky-500/10 text-sky-700 dark:text-sky-400`。
- **失败 / 异常 / 离线 / 危险操作**：`destructive`（`bg-destructive/10 text-destructive`）。
- **已停用 / 已吊销 / 已拒绝**：`bg-muted text-muted-foreground`。

---

## 3. 字体与排印规范

- **无衬线字体（`--font-sans`）**：`'Inter', 'Noto Sans SC', system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif`
- **等宽字体（`--font-mono`）**：`'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace`
- **数字对齐**：所有配额百分比、KPI 数值、表格 Token/耗时/切片数、版本号与分页数统一使用 `tabular-nums`。

| 层级 | 字号与字重 | 典型场景 |
|------|------------|----------|
| 页面主标题（H1） | `text-xl font-semibold tracking-tight` | 管理/工作台页头 |
| KPI 大数值 | `text-2xl` / `text-3xl font-bold tracking-tight tabular-nums` | 用量监控、评测中心通过率 |
| 区块标题（H2） | `text-sm` / `text-base font-semibold` | 图表卡片标题、编辑区标题、弹窗标题 |
| 正文与对话 | `text-[13.5px] leading-7`（Markdown `leading-[1.75]`） | AI 回复、用户气泡 |
| 表格与导航 | `text-[13px]` | 侧栏导航项、数据表单元格 |
| 辅助信息与说明 | `text-xs` / `text-[11.5px]` `text-muted-foreground` | 页头副标题、表头、表单标签 |
| 元数据与微角标 | `text-[10.5px]` / `text-[10px]` `font-mono` | 模型名、引用得分、Trace ID、`⌘K` 键帽 |

---

## 4. 全局外壳与布局规范

### 4.1 Workspace Shell（`WorkspaceLayout.vue`）

- **整体框架**：`h-screen w-screen overflow-hidden flex`，侧栏固定高度、主列 `min-w-0 flex-1 flex-col overflow-hidden`，各页面独立内部滚动（`h-full overflow-y-auto`）。
- **左侧导航栏**：展开 `w-[252px]`，收起 `w-[60px]`（`transition-all duration-200`）。
  - 顶部品牌栏 `h-12`：圆角黑底白字 `A` 徽标 + `企业知识助手` + 收起按钮。
  - 主操作按钮：全宽圆角胶囊 `+ 新建对话`（`rounded-full bg-surface-pill`）。
  - 导航分组标签：`text-[11px] font-medium text-muted-foreground`，固定顺序：
    1. `创作`：智能问答（`/`）、提示词工作台（`/prompts`）、智能体编排（`/agents`）
    2. `文件夹`：Project-lite 对话文件夹树（`SidebarFoldersSection.vue`）——支持单色图标与 7 种低饱和微色点、置顶与拖拽排序、文件夹级默认模式/默认知识库/专属系统指令（新建对话自动继承，顶部 `+ 新建对话` 默认进入未归类）、筛选自动展开与隐藏空项、批量多选移动/归档/删除、折叠态持久化、未归类对话时间分组（`置顶 / 今天 / 近 7 天 / 更早`）、三策略保护删除弹窗、右侧归档抽屉、收起态快捷 `Popover` 及 `⌘K` 文件夹与跨对话消息正文检索
    3. `管理`（仅 `effectiveIsAdmin` 可见）：知识库存储、MCP 与连接器、用量与配额、日志与追踪、API 密钥、异步任务、成员与权限
    4. `优化`：评测中心（`/evaluations`）
  - 底部固定区：独立 `SidebarStatusCard`（展开态紧凑配额与状态卡 / 收起态药丸触发器，支持四态健康点消除假绿灯、角色自适应「空间 / 个人」双维度配额与 `80%`/`100%` 语义变色进度条、运行中异步任务脉冲角标、60s 可见性感知静默刷新；点击右侧弹出 `Popover` 诊断面板展示双维度配额明细、全部 6 项服务状态及按权限快捷跳转）+ 独立 `系统设置` 按钮（动态展示 `/health.version`）。
- **顶部工具栏**：高度 `h-12`、`border-b border-border px-4`。
  - 左侧：工作空间下拉选择器 + `/` + 当前页面标题面包屑。
  - 右侧：`搜索... ⌘K` 胶囊触发器、`管理员视角 / 成员视角` 切换胶囊、`API 文档` 抽屉触发器、主题切换按钮（`Sun` / `Moon`）、用户头像菜单（`w-60`，含近 30 天个人 Token 用量/配额进度条、直达 `/profile` 各页签的快捷菜单、`系统设置` 与 `退出登录`）。

### 4.2 页面容器宽度与分栏阶梯

- **登录门户（`LoginView`）**：桌面端 `lg:grid-cols-[minmax(440px,1.08fr)_1fr]` 左右分栏（左侧 `bg-sidebar` + `.login-grid-bg` 暖灰点阵底纹展示品牌徽标、版本、默认工作空间、3 张单色核心能力卡、动态安全基线胶囊与非阻塞 `LoginServiceStatus` 6 项服务诊断 `Popover`；右侧 `bg-background` 居中 `max-w-[400px]` 聚焦表单，支持用户名/工号/唯一邮箱识别微角标、Caps Lock 大写锁定提示、「记住账号」与 `localStorage`/`sessionStorage` 双存储「保持登录」、场景提示条 `?reason=expired|revoked|logout`、安全原路回跳 `?redirect=`、剩余尝试次数与锁定倒计时 `tabular-nums`、脱敏在线设备摘要 `LoginConflictDialog` 及 `LoginHelpDialog` 帮助指引；移动端自动折叠为紧凑顶栏 + 表单）
- **个人中心（`ProfileView`）**：`mx-auto max-w-5xl space-y-6`（顶部身份 Hero 卡片含 64px 可点击裁剪头像、在线点、角色徽章、安全评分微标与导出/设置按钮；桌面端 `lg:grid-cols-12` 左 3 列粘性菜单 + 右 9 列内容区，移动端横向胶囊标签；支持 `?tab=basic|security|ai|usage|api-keys`，内置 HTML5 `<canvas>` 256×256 头像裁剪弹窗、改密强制校验旧密码与安全审计、AI 个性化回复指令与长期记忆集中治理、以及基于 `BaseEChart` 的个人每日 Token 折线与模型分布空心环图与三层配额条）
- **系统设置（`SettingsView`）**：`mx-auto max-w-5xl px-6 py-6 sm:px-10 space-y-6`（桌面端 `lg:grid-cols-12` 左 3 列粘性分组导航 + 右 9 列内容区，移动端横向胶囊导航；按权限与视角分层展示，其中 `个人与账号` 分组面向全员提供「我的 API 密钥」受限自助管理页签并联动 `/profile` 个人中心）
- **提示词中心（`PromptsHubView`）**：`mx-auto max-w-6xl px-6 py-6 sm:px-10 space-y-6`（标题栏与新建/导入入口、紧凑 AI 一键生成 Hero、4 张可点击联动 KPI 卡片、状态/分类/可见性/排序筛选栏、含置顶/可见性/变量数/智能体绑定徽章的富卡片网格、克隆/导出/归档及引用保护删除确认弹窗）。
- **控制台列表与分析页**（`AgentBuilder`、`Documents`、`AdminMcp`、`UsageAnalytics`、`LogsTrace`、`ApiKeys`、`Batches`、`AdminUsers`、`Evaluations`）：`mx-auto max-w-6xl px-6 py-6 sm:px-10 space-y-6`；其中 `AgentBuilder` 提供单智能体编排控制台（4 张可点击联动 KPI 卡片、左侧搜索/状态/分类筛选与丰富卡片列表、右侧四 Tab 编辑器 `基础与人设 / 知识与检索 / 工具与审批 / 发布与权限`，支持从提示词库导入、6 个预设模板与 JSON 导入导出、克隆与默认智能体治理、版本快照发布与一键回滚及 7 天单色 ECharts 观测抽屉 `AgentDetailSheet`、以及带未保存草稿覆盖与 HITL 审批演练的实时 SSE 调试沙盒 `AgentPlaygroundSheet`）；其中 `Documents` 提供三 Tab 知识库存储治理控制台（嵌入就绪与模型漂移横幅、4 张可点击联动 KPI 卡片、含健康点/部门标签/配额条/绑定徽章的知识库卡片网格与创建/编辑/成员权限/重算向量/重新切分/归档/删除保护弹窗；`文档列表` 支持多维筛选排序、拖拽多文件与文件夹批量上传、在线 Markdown/TXT 录入、SHA-256 去重、多选批量启停/重试/跨库移动/删除与右侧三 Tab 详情抽屉 `切片治理 / 原文与元数据 / 索引诊断`；`召回测试工坊` 支持跨库联合召回、模式/Top-K/权重/阈值/重排调节、关键词高亮、切片定位及一键沉淀评测集；`存储与索引健康` 展示磁盘统计、模型/维度分布、单库配额重索引与孤儿文件审计清理）；其中 `AdminMcp` 提供连接器治理控制台（顶部 `enable_mcp_tools` 关闭提示条、4 张可点击联动 KPI 卡片、搜索与状态/协议/分类筛选、批量健康巡检、连接器卡片含状态点/前缀冲突告警/微统计/Top 3 工具试跑入口，以及新建/编辑弹窗（含无密钥快捷模板、可视化 Fernet 脱敏鉴权头编辑器、前缀预览与保存前草稿探测）、右侧四 Tab 详情抽屉（`工具目录 / 资源与提示词 / 调用观测 / 连接与安全`）和基于 `input_schema` 的表单/JSON 在线工具试跑弹窗）；`UsageAnalytics` 提供三 Tab 用量与四层配额治理控制台（`用量总览 / 配额治理 / 成本与定价`、今日至 90 天时间窗、模型/模式/来源/部门全局筛选、周期环比 Delta 与月度 Run-rate 预测、4 类单色系 ECharts 趋势/分布/延迟/异常率图表、部门成本分摊与模型自定义定价目录、两步预览历史重算、CSV/JSON 导出及 `/logs` 一键下钻）；`Batches` 支持顶部可点击联动 KPI 卡片、可折叠 Worker 节点与队列诊断面板、多选批量操作栏与增强日志终端 Drawer（关键字/错误筛选、复制与 `.log` 导出）；`ApiKeys` 支持五态徽章、顶部可点击 KPI 联动筛选、空间/个人来源与 Scope 过滤、多选批量吊销/删除、平滑轮换弹窗与右侧可观测详情抽屉（单色系 ECharts 趋势图、调用与审计时间线、在线自检及 OpenAI SDK 代码片段）；`LogsTrace` 提供双 Tab 观测与审计控制台（顶部可点击联动 KPI 卡片、SSE 实时监听开关与增量提示、多维筛选排序分页含 `agent_id` 与 `prompt_id` 联动、CSV/JSONL 导出、超管历史清理弹窗、可展开瀑布图与引用/审计关联抽屉、`request_id` 跨表溯源及追踪一键沉淀评测集闭环）。
- **智能问答与画布（`ChatView`）**：无外边距全幅分栏（`SplitterGroup`），子工具栏 `h-10`（左侧含所属文件夹下拉切换胶囊、行内可编辑标题、分支来源返跳徽标、置顶与消息数、「文件夹指令」Tooltip 轻徽标、当前智能体微徽标及已绑定的提示词模板可解除胶囊；右侧含对话内搜索 `⌘F`、上下文与记忆抽屉、文档画布开关及含分支/导出 MD·JSON/清空历史的对话操作菜单）；输入器底部操作栏内置紧凑提示词模板（`/` 快捷唤起与变量渲染）、联网搜索、附带画布、会话参数覆盖角标、智能体切换下拉器与剪贴板粘贴图片解析；空对话融合文件夹上下文摘要卡片、当前智能体开场白/`starter_prompts` 与知识库动态推荐问题卡片；消息区支持智能体身份头部、实时流式阶段条、正文 `[n]` 可点击行内角标、知识库/网页/附件来源区分与四维评分抽屉 `ChatCitationSheet`、编辑重发/重新生成候选版本切换 `‹ 1/2 ›`/分支对话/赞踩反馈 Popover/沉淀评测集 `ChatToEvalDialog`/Trace 下钻、持久化与实时 HITL 审批卡片（含拒绝理由输入）、AI 追问建议胶囊与智能贴底滚动悬浮按钮；右画布 `ChatCanvasPanel` 默认 `54%`（`min-size: 35`），纸张卡片 `max-w-[740px] min-h-[600px] px-8 py-8`，支持多画布文档切换/新建/删除、1.5s 防抖自动保存、已入库徽章、AI 辅助改写 Unified Diff Sheet 及版本历史行级 Diff 对比。`<SplitterGroup>` 须绑定 `:key="canvasOpen ? (canvasExpanded ? 'max' : 'split') : 'chat'"` 以确保打开时分栏比例立即生效。
- **Prompt Studio（`PromptStudioView`）**：全幅 `lg:grid-cols-12` 6/6 左右均分（左侧三 Tab 编辑器：`提示词编辑` 含 System/User 双 `PromptCodeMirror` 与变量快捷插入、`变量与预览` 含变量 Schema 定义与实时渲染预览、`模型与上下文` 含动态定价模型目录、采样/惩罚参数、`text/json_object/json_schema` 校验与默认知识库绑定；右侧 `bg-surface-canvas` 三模式沙盒：`单模型调试` 支持多轮历史、`双模型对比`、`版本 A/B` 对比，配备测试用例预设、IME 守卫输入、红色中止按钮、MD/原文/JSON 视图切换、Schema 校验徽章、知识库命中切片与费用差异汇总；配套 `PromptOptimizeSheet` 定向优化行级 Diff 抽屉、`PromptDetailSheet` 版本回滚/7 天单色系 ECharts 观测/SDK 抽屉、`PromptSettingsDialog` 与 `PromptToEvalDialog`）。

---

## 5. 组件、圆角与交互模式

- **基础组件库**：统一复用 `src/components/ui/` 中的 shadcn-vue（Reka UI）组件，禁止重新造轮子或编写裸原生弹出层。
- **圆角阶梯**：
  - 胶囊按钮、过滤标签、状态徽章、输入发送器：`rounded-full`
  - 区块卡片、数据表外框、HITL 卡片、编辑器容器、画布纸张：`rounded-2xl`（Prompt Hero：`rounded-3xl`）
  - 内部子块、图标底托、代码预览框：`rounded-xl` / `rounded-lg`
- **按钮层级**：
  - 页面级主操作（创建/上传/保存并发布/发起评测/运行对比）：实心 `Button` + `rounded-full`
  - 次要操作（双模型对比 / 智能优化 / 新建知识库）：`variant="outline"` + `rounded-full`
  - 表格行内/卡片底部轻操作：`variant="ghost" size="xs"` / `size="icon-xs"`
- **数据表规范**：外框 `overflow-hidden rounded-2xl border border-border bg-card`；表头 `border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground`；行分割 `divide-y divide-border/70`，悬停 `hover:bg-surface-subtle`。
- **弹窗与抽屉**：
  - 创建/表单交互使用 `Dialog`（`sm:max-w-xs` / `sm:max-w-sm` / `sm:max-w-md`）。
  - 危险删除操作统一复用 `ConfirmDialog.vue`（确认按钮采用 `<Button>`，避免 `AlertDialogAction` 关闭竞态）。
  - 详情检查（引用切片、优化建议 Diff、调用链瀑布图、任务日志、API 接入指南）统一使用右侧 `Sheet`（`w-[90vw] sm:max-w-md` 或 `w-[92vw] sm:max-w-lg`）。
- **消息反馈**：所有异步操作结果通过 `vue-sonner` `toast.success` / `toast.info` / `toast.error` 反馈。
- **HITL 审批卡片**：使用 `rounded-2xl border border-amber-500/35 bg-amber-500/5 p-4`，包含标题、状态胶囊、摘要、等宽参数 `<dl>` 列表以及 `待审批` 状态下的「批准执行」与「拒绝」按钮。

---

## 6. 专业富交互模块规范

### 6.1 Tiptap v3 协作文档画布（`CanvasTiptapEditor.vue`）

- 放置于 `bg-surface-canvas` 背景上的 `bg-card` 纸张容器内，工具栏保持单行清爽（`H1 H2 H3`、`B I`、无序/有序列表、引用、表格、撤销/重做）。
- 正文排版由 `.tiptap-canvas .ProseMirror` 控制：字号 `14.5px`、行高 `1.75`、最小高度 `420px`；表格采用极简横线（`border-b`），无竖线网格。

### 6.2 CodeMirror 6 提示词编辑器（`PromptCodeMirror.vue`）

- 通过 `MatchDecorator` + `ViewPlugin` 实时识别 `{{variable}}` 并渲染为 `.cm-var-pill` 等宽胶囊（`border border-border bg-secondary px-1.5 py-0.5 font-mono text-[12px]`）。
- 支持 `{{` 前缀自动补全与自动换行（`EditorView.lineWrapping`），正文最小高度 `320px`。

### 6.3 ECharts 6 单色系图表（`BaseEChart.vue`）

- 统一使用 `BaseEChart.vue` 按需注册 CanvasRenderer 与 `Line / Bar / Pie / Radar`，开启 `autoresize` 与透明背景，字体继承 `'Inter', 'Noto Sans SC', system-ui, sans-serif`。
- **单色系调色板**（随 `theme.isDark` 动态切换）：
  - **浅色**：主序列 `#141413`、次序列 `#4E4E4A` / `#878782` / `#C5C5BF`、坐标轴文字 `#6B6B67`、网格线 `rgba(20,20,19,0.07)`、填充 `rgba(20,20,19,0.05)`。
  - **深色**：主序列 `#F4F4F2`、次序列 `#A8A8A4` / `#70706C` / `#484845`、坐标轴文字 `#A1A19D`、网格线 `rgba(255,255,255,0.08)`、填充 `rgba(244,244,242,0.08)`。
- **4 类标准图表**：
  1. **Token 消耗趋势**：平滑折线（输入实线 + 微填充，输出虚线），Y 轴 `{value}M`。
  2. **模型用量分布**：空心环图（`radius: ['52%', '74%']`），隐藏饼面标签，图例置于底部。
  3. **TTFT 与 P95 总耗时**：柱线组合（TTFT 圆角柱 `borderRadius: [4,4,0,0]`，P95 平滑折线），Y 轴 `{value}ms`。
  4. **五维能力雷达与回归趋势（评测中心）**：左侧五维雷达 `radius: '64%'`（基线虚线 `#8C8C88`，候选实线 + 轻面积填充）；右侧同评测集历史回归趋势平滑折线（支持点选切换历史报告，单次任务时自动切换为分分类均分对比圆角柱图）。

---

## 7. 动效、无障碍与代码约束

- **动效系统**：统一复用 `src/styles/index.css` 的运动令牌（`--ease-out-expo`、`--dur-fast: 150ms`、`--dur-base: 220ms`、`--dur-slow: 300ms`）、CSS 关键帧与 Vue Transition / TransitionGroup（`fade`、`page`、`view-fade` 非阻塞路由并发切换、`panel-fade`、`slide-down`、`scale-fade`、`drawer-right`、`list`、`chip`、`icon-swap`、`msg-in`、`collapse-grid`、`animate-canvas-in`、`animate-canvas-pulse`、`animate-bar-grow`、`animate-collapsible-down/up`、`auth-curtain` / `auth-phase` 全局登录登出过渡帷幕、`auth-check-draw` 勾号路径描边、`auth-ring-expand` 单次扩散光晕、`auth-arc-spin` 精度圆弧、`login-stagger` 登录页错落入场）；工作台启用路由空闲/悬停预加载与顶栏延迟进度条，文档画布支持打开/关闭/展开全屏/还原分栏四态平滑过渡（`data-canvas-motion`），并配备主题切换全局过渡（`html.theme-transitioning`）、ECharts 进场/更新动画及控件按压反馈（`active:scale-[0.97]`）；全局支持 `@media (prefers-reduced-motion: reduce)` 降级。
- **无障碍与键盘体验**：
  - 仅图标按钮必须具备 `aria-label` 与必要 `title`。
  - 全局支持 `⌘K` / `Ctrl+K` 唤起命令面板、`ESC` 关闭浮层。
  - 聊天输入框严格守卫中文输入法合成态（`event.isComposing || event.keyCode === 229`），避免拼音回车误发送；`Shift+Enter` 换行，`Enter` 发送；流式生成时发送按钮切换为 `aria-label="停止响应"` 的红色方形中止按钮。
- **自定义滚动条**：细窄半透明圆角滑块（全局 `8px`，`textarea` `6px`），遵循 `scrollbar-width: thin`。
- **模板规范**：Prettier 启用 `semi: false`；禁止在 Vue 模板事件属性中书写多语句表达式，所有复合逻辑必须提取到 `<script setup>` 函数中。
