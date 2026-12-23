export interface TokenUsage {
  prompt_tokens?: number
  completion_tokens?: number
  total_tokens?: number
  ttft_ms?: number
  latency_ms?: number
  tool_calls_count?: number
}

export interface ApprovalToolCall {
  id: string
  name: string
  args: Record<string, unknown>
  server_name?: string
}

export interface ApprovalPayload {
  interrupt_id: string
  type?: string
  tools: ApprovalToolCall[]
}

export interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  timestamp: Date
  sources?: Source[]
  steps?: AgentStep[]
  reasoning?: string
  usage?: TokenUsage
  pendingApproval?: ApprovalPayload | null
  backendId?: number
  status?: 'streaming' | 'done' | 'stopped' | 'error'
}

export interface Source {
  source: string
  content: string
  kb_id?: string
  kb_name?: string
  doc_id?: string
  chunk_index?: number
  score?: number
  vec_score?: number
  lex_score?: number
  rrf_score?: number
  rerank_score?: number | null
  match_type?: string
}

export interface AgentStep {
  step: number
  action: string
  input: string
  output: string
  duration_ms: number
  name?: string
  source?: string
  server_name?: string
  ts?: number
}

export interface Conversation {
  id: string
  title: string
  messages: Message[]
  mode?: 'agent' | 'rag'
  kb_ids?: string[]
  createdAt: Date
  updatedAt: Date
}

export interface ChatRequest {
  message: string
  conversation_id?: string
  use_agent?: boolean
  mode?: 'agent' | 'rag'
  kb_ids?: string[]
}

export interface ChatResponse {
  conversation_id: string
  answer: string
  sources: Source[]
  steps?: AgentStep[]
  usage?: TokenUsage
}

export interface ChatSuggestion {
  id: string
  title: string
  question: string
  source: string
}

export interface ConversationSummaryItem {
  conversation_id: string
  title: string
  mode?: 'agent' | 'rag'
  kb_ids?: string[]
  latest: string
}

export interface ConversationMessageDTO {
  id: number
  role: string
  content: string
  reasoning?: string
  sources?: Source[]
  steps?: AgentStep[]
  usage?: TokenUsage
  metadata?: string
  timestamp: string
}

export interface SSEEvent {
  event:
    | 'meta'
    | 'token'
    | 'sources'
    | 'steps'
    | 'step'
    | 'reasoning'
    | 'usage'
    | 'approval_required'
    | 'done'
    | 'error'
    | 'saved_msg_ids'
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: any
}

export interface KnowledgeBase {
  id: string
  name: string
  description: string
  visibility: 'public' | 'restricted'
  chunk_size: number
  chunk_overlap: number
  embedding_model: string
  doc_count: number
  chunk_count: number
  created_by?: string | null
  created_at: string
  updated_at: string
}

export interface KBMember {
  user_id: string
  username: string
  display_name: string
  role: 'viewer' | 'editor' | 'owner'
}

export interface RetrievalHit {
  kb_id: string
  kb_name: string
  doc_id: string
  source: string
  chunk_index: number
  content: string
  score: number
  vec_score: number
  lex_score: number
  rrf_score: number
  rerank_score?: number | null
  match_type: string
}

export interface DocumentInfo {
  id: string
  kb_id?: string
  kb_name?: string
  filename: string
  size: number
  content_type: string
  status?: string
  progress?: number
  error_message?: string
  uploaded_at: string
  updated_at?: string
  chunk_count: number
}

export interface DocumentChunk {
  index: number
  content: string
  token_count?: number
  metadata?: Record<string, unknown>
}

export interface DocumentDetail extends DocumentInfo {
  original_content: string
  chunks: DocumentChunk[]
}

export interface UploadResponse {
  id: string
  filename: string
  status: string
  message?: string
}

export interface BulkUploadResponse {
  total: number
  success: number
  failed: number
  results: UploadResponse[]
}

export interface ServiceStatus {
  name: string
  status: string
  info?: string
}

export interface HealthStatus {
  status: string
  version: string
  server_time?: string
  uptime_seconds?: number
  services?: ServiceStatus[]
  milvus_connected?: boolean
  db_connected?: boolean
  pgvector_enabled?: boolean
  redis_connected?: boolean
  worker_alive?: boolean
  llm_configured: boolean
  embedding_ready?: boolean
}

export interface UserInfo {
  id: string
  username: string
  role: string
  display_name: string
  created_at: string
  employee_id?: string | null
  avatar_url?: string
  phone?: string
  is_active?: boolean
  is_online?: boolean
  is_super_admin?: boolean
  permissions?: string[]
}

export interface PermissionItem {
  key: string
  label: string
}

export interface PermissionGroup {
  group: string
  label: string
  perms: PermissionItem[]
}

export interface PermissionCatalog {
  groups: PermissionGroup[]
}

export interface ImportRow {
  employee_id: string
  username: string
  display_name: string
  password: string
}

export interface ImportResultItem {
  employee_id: string
  username?: string
  status: string
  reason?: string
}

export interface EmployeeIdCheckItem {
  employee_id: string
  registered: boolean
}

export interface UserDataStats {
  conversations: number
  messages: number
  facts: number
  summaries: number
}

export interface UserMessageItem {
  id: number
  conversation_id: string
  role: string
  content: string
  timestamp: string
  title?: string
}

export interface UserFactItem {
  id: number
  content: string
  created_at?: string
}

export interface UserSummaryItem {
  id: number
  conv_id: string
  summary: string
  title?: string
  created_at?: string
}

export interface ModelItem {
  id: string
  name: string
  dim?: number
  size_gb?: number
  cached?: boolean
  description?: string
}

export interface EmbeddingStatus {
  provider: string
  model: string
  ready: boolean
  reason: string
}

export type AgentConfigMap = Record<string, string | number | boolean | null | undefined>

export interface AgentConfigResponse {
  config: AgentConfigMap
  defaults: AgentConfigMap
  sections?: Record<string, string[]>
}

export interface EmbeddingStreamEvent {
  event?: 'progress' | 'done' | 'error'
  data?: Record<string, unknown>
  stage?: string
  status?: string
  message?: string
  detail?: string
  progress?: number
  percent?: number
  done?: number
  total?: number
}

export interface McpToolInfo {
  name: string
  description?: string
}

export interface McpServer {
  id: string
  name: string
  description: string
  transport: 'streamable_http' | 'sse'
  url: string
  headers_masked: Record<string, string>
  enabled: boolean
  require_approval: boolean
  timeout_seconds: number
  cached_tools: McpToolInfo[]
  last_status: string
  last_error: string
  last_checked_at?: string | null
  created_at: string
  updated_at: string
}

export interface McpServerPayload {
  name: string
  description?: string
  transport: 'streamable_http' | 'sse'
  url: string
  headers?: Record<string, string>
  enabled: boolean
  require_approval: boolean
  timeout_seconds: number
}

export interface McpTestResult {
  ok: boolean
  error?: string
  tools: McpToolInfo[]
}

export interface DailyUsagePoint {
  date: string
  calls: number
  tokens: number
  errors: number
  avg_latency_ms: number
}

export interface DashboardOverview {
  total_kbs: number
  total_docs: number
  ready_docs: number
  pending_docs: number
  failed_docs: number
  total_chunks: number
  total_users: number
  employees: number
  employees_online: number
  admins: number
  admins_online: number
  total_conversations: number
  calls_7d: number
  tokens_7d: number
  avg_latency_ms_7d: number
  daily_usage: DailyUsagePoint[]
}

export interface AuditLogItem {
  id: number
  user_id?: string | null
  username: string
  action: string
  resource_type: string
  resource_id: string
  detail: Record<string, unknown>
  ip_address: string
  request_id: string
  created_at: string
}

export interface LlmUsageLogItem {
  id: number
  user_id?: string | null
  username: string
  conversation_id?: string | null
  mode: string
  provider: string
  model: string
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  ttft_ms: number
  latency_ms: number
  tool_calls_count: number
  status: string
  error_message: string
  created_at: string
}

export interface PaginatedResponse<T> {
  total: number
  page: number
  page_size: number
  items: T[]
}
