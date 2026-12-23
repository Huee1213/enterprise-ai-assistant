export interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  timestamp: Date
  sources?: Source[]
  steps?: AgentStep[]
  reasoning?: string
  backendId?: number
  status?: 'streaming' | 'done' | 'stopped' | 'error'
}

export interface Source {
  source: string
  content: string
}

export interface AgentStep {
  step: number
  action: string
  input: string
  output: string
  duration_ms: number
  name?: string
  ts?: number
}

export interface Conversation {
  id: string
  title: string
  messages: Message[]
  createdAt: Date
  updatedAt: Date
}

export interface ChatRequest {
  message: string
  conversation_id?: string
  use_agent: boolean
}

export interface ChatResponse {
  conversation_id: string
  answer: string
  sources: Source[]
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
  latest: string
}

export interface ConversationMessageDTO {
  id: number
  role: string
  content: string
  metadata?: string
  timestamp: string
}

export interface SSEEvent {
  event: 'token' | 'sources' | 'steps' | 'step' | 'reasoning' | 'done' | 'error' | 'saved_msg_ids'
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: any
}

export interface DocumentInfo {
  id: string
  filename: string
  size: number
  content_type: string
  uploaded_at: string
  chunk_count: number
}

export interface DocumentChunk {
  index: number
  content: string
}

export interface DocumentDetail extends DocumentInfo {
  original_content: string
  chunks: DocumentChunk[]
}

export interface UploadResponse {
  id: string
  filename: string
  status: string
  message: string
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
  milvus_connected: boolean
  redis_connected?: boolean
  llm_configured: boolean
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
}

export interface EmbeddingStreamEvent {
  stage?: string
  status?: string
  message?: string
  detail?: string
  progress?: number
  done?: number
  total?: number
}
