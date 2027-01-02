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

export interface ChatRuntimeConfig {
  model?: string | null
  temperature?: number | null
  max_tokens?: number | null
  enable_web_search?: boolean | null
  strict_citation?: boolean | null
  enable_memory?: boolean | null
  include_canvas_context?: boolean | null
}

export interface ChatRecommendedModel {
  id: string
  display_name: string
  provider: string
  input_price_per_m: number
  output_price_per_m: number
  is_default?: boolean
}

export interface ChatMetaOption {
  key: string
  label: string
  description?: string
}

export interface ChatMeta {
  default_model: string
  llm_provider: string
  llm_configured: boolean
  enable_web_search: boolean
  enable_hitl: boolean
  hitl_enforced: boolean
  recommended_models: ChatRecommendedModel[]
  feedback_reasons: ChatMetaOption[]
  canvas_ai_actions: ChatMetaOption[]
}

export interface MessageFeedback {
  rating: 'up' | 'down'
  reasons?: string[]
  comment?: string
  updated_at?: string
}

export interface MessageVariant {
  content: string
  model?: string
  agent_id?: string | null
  agent_name?: string
  reasoning?: string
  sources?: Source[]
  steps?: AgentStep[]
  usage?: TokenUsage
  trace_id?: string | null
  status?: 'streaming' | 'done' | 'stopped' | 'error' | 'waiting_approval'
  created_at?: string
}

export interface ChatDiffLine {
  type: 'equal' | 'add' | 'remove'
  text: string
}

export interface MessageHitl {
  tool: string
  title: string
  summary: string
  payload: Record<string, string>
  status: 'pending' | 'approved' | 'rejected'
  reason?: string
}

export interface ChatAttachmentItem {
  id: string
  filename: string
  relative_path: string
  kind: 'document' | 'image'
  content_type: string
  file_size: number
  char_count: number
  preview?: string
  truncated?: boolean
  status?: 'ready' | 'error'
  error?: string
}

export interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  agent_id?: string | null
  agent_name?: string
  content: string
  model?: string
  trace_id?: string | null
  timestamp: Date
  sources?: Source[]
  attachments?: ChatAttachmentItem[]
  steps?: AgentStep[]
  reasoning?: string
  usage?: TokenUsage
  hitl?: MessageHitl | null
  pendingApproval?: ApprovalPayload | null
  feedback?: MessageFeedback | null
  variants?: MessageVariant[]
  active_variant_index?: number
  followups?: string[]
  edited_at?: string | null
  backendId?: number
  status?: 'streaming' | 'done' | 'stopped' | 'error' | 'waiting_approval'
}

export interface Source {
  source_type?: 'kb' | 'web' | 'attachment'
  source: string
  title?: string
  url?: string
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
  index?: number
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
  meta?: string
  ts?: number
}

export interface Conversation {
  id: string
  title: string
  messages: Message[]
  mode?: 'agent' | 'rag'
  kb_ids?: string[]
  folder_id?: string | null
  agent_id?: string | null
  prompt_id?: string | null
  runtime_config?: ChatRuntimeConfig
  forked_from_conversation_id?: string | null
  forked_from_message_id?: number | null
  checkpoint_epoch?: number
  is_pinned?: boolean
  is_archived?: boolean
  archived_at?: string | null
  message_count?: number
  createdAt: Date
  updatedAt: Date
}

export interface ChatRequest {
  message: string
  conversation_id?: string
  use_agent?: boolean
  mode?: 'agent' | 'rag'
  kb_ids?: string[]
  attachment_ids?: string[]
  folder_id?: string | null
  agent_id?: string | null
  prompt_id?: string | null
  prompt_variables?: Record<string, string>
  runtime_overrides?: ChatRuntimeConfig
  canvas_artifact_id?: string | null
  regenerate_message_id?: number | null
}

export interface ChatResponse {
  conversation_id: string
  answer: string
  sources: Source[]
  steps?: AgentStep[]
  usage?: TokenUsage
  trace_id?: string | null
}

export interface ChatSuggestion {
  id: string
  title: string
  question: string
  source: string
}

export interface ConversationSummaryItem {
  conversation_id: string
  folder_id?: string | null
  agent_id?: string | null
  prompt_id?: string | null
  title: string
  mode?: 'agent' | 'rag'
  kb_ids?: string[]
  runtime_config?: ChatRuntimeConfig
  forked_from_conversation_id?: string | null
  forked_from_message_id?: number | null
  checkpoint_epoch?: number
  is_pinned?: boolean
  is_archived?: boolean
  archived_at?: string | null
  message_count?: number
  created_at?: string
  latest: string
}

export interface ConversationMessageDTO {
  id: number
  role: string
  agent_id?: string | null
  agent_name?: string
  model?: string
  trace_id?: string | null
  status?: 'streaming' | 'done' | 'stopped' | 'error' | 'waiting_approval'
  content: string
  reasoning?: string
  sources?: Source[]
  attachments?: ChatAttachmentItem[]
  steps?: AgentStep[]
  hitl?: MessageHitl | null
  pending_approval?: ApprovalPayload | null
  feedback?: MessageFeedback | null
  variants?: MessageVariant[]
  active_variant_index?: number
  followups?: string[]
  usage?: TokenUsage
  edited_at?: string | null
  metadata?: string
  timestamp: string
}

export interface UserMemoryItem {
  id: number
  content: string
  updated_at: string
}

export interface ConversationContextResponse {
  conversation_id: string
  mode: 'agent' | 'rag'
  checkpoint_epoch: number
  runtime_config: ChatRuntimeConfig
  workspace_policy: { name: string; hitl_enforced: boolean }
  global_defaults: {
    model: string
    temperature?: number | null
    max_tokens?: number | null
    enable_web_search: boolean
    strict_citation: boolean
  }
  agent: { id: string; name: string; model: string; strict_citation: boolean } | null
  folder: { id: string; name: string; has_instructions: boolean; system_prompt: string } | null
  prompt: { id: string; name: string; current_version: number } | null
  knowledge_bases: { id: string; name: string; visibility: string }[]
  active_attachments: ChatAttachmentItem[]
  canvas_artifact: {
    id: string
    title: string
    active_version: number
    char_count: number
  } | null
  summary: { id?: number; summary: string; updated_at: string } | null
  memories: UserMemoryItem[]
  stats: {
    message_count: number
    total_tokens: number
    cost_usd_micros: number
    llm_calls: number
  }
}

export interface ChatToEvalPayload {
  dataset_id?: string | null
  new_dataset_name?: string
  category?: string
  query?: string
  expected?: string
  context_hint?: string
  kb_ids?: string[]
  tags?: string[]
}

export interface ChatToEvalResult {
  dataset_id: string
  dataset_name: string
  created_dataset: boolean
  case_id: string
  case_count: number
}

export interface ArtifactDiffResponse {
  artifact_id: string
  from_version: string
  from_label: string
  to_version: string
  to_label: string
  from_markdown: string
  to_markdown: string
  diff_lines: ChatDiffLine[]
  added_lines: number
  removed_lines: number
}

export interface ArtifactAiEditResponse {
  artifact_id: string
  action: string
  original_markdown: string
  revised_markdown: string
  revised_html: string
  summary: string
  model: string
  usage: TokenUsage
  diff_lines: ChatDiffLine[]
  added_lines: number
  removed_lines: number
}

export interface SSEEvent {
  event:
    | 'meta'
    | 'status'
    | 'token'
    | 'sources'
    | 'steps'
    | 'step'
    | 'reasoning'
    | 'followups'
    | 'usage'
    | 'approval_required'
    | 'trace_id'
    | 'done'
    | 'error'
    | 'saved_msg_ids'
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: any
}

export type ChunkStrategy = 'smart_markdown' | 'recursive' | 'paragraph' | 'qa_pair'
export type KbIndexHealth = 'healthy' | 'needs_reindex' | 'partial_vector' | 'error' | 'empty'
export type DuplicatePolicy = 'keep_both' | 'skip' | 'overwrite' | 'reject'

export interface KnowledgeBase {
  id: string
  name: string
  description: string
  visibility: 'public' | 'department' | 'private' | 'restricted'
  allowed_departments: string[]
  chunk_size: number
  chunk_overlap: number
  chunk_strategy: ChunkStrategy
  custom_separator: string
  storage_quota_mb: number | null
  tags: string[]
  is_archived: boolean
  embedding_model: string
  doc_count: number
  ready_doc_count: number
  processing_doc_count: number
  failed_doc_count: number
  disabled_doc_count: number
  chunk_count: number
  vectorized_chunk_count: number
  vector_coverage_pct: number
  storage_bytes: number
  member_count: number
  bound_agent_count: number
  bound_api_key_count: number
  bound_eval_dataset_count: number
  index_health: KbIndexHealth
  created_by?: string | null
  created_at: string
  updated_at: string
}

export interface KBMember {
  user_id: string
  username: string
  display_name: string
  department?: string
  role: 'viewer' | 'editor' | 'owner'
}

export interface KbMemberCandidate {
  id: string
  username: string
  display_name: string
  department: string
  role: string
}

export interface KbBindingItem {
  id: string
  name: string
  status?: string
}

export interface KbBindings {
  kb_id: string
  kb_name: string
  agents: KbBindingItem[]
  api_keys: KbBindingItem[]
  eval_datasets: KbBindingItem[]
  total_bindings: number
}

export interface EmbeddingStatusInfo {
  provider: string
  model: string
  ready: boolean
  reason: string
}

export interface KnowledgeSummary {
  total_kbs: number
  active_kbs: number
  archived_kbs: number
  drifted_kb_count: number
  total_docs: number
  ready_docs: number
  processing_docs: number
  failed_docs: number
  disabled_docs: number
  total_chunks: number
  vectorized_chunks: number
  vector_coverage_pct: number
  total_storage_bytes: number
  storage_backend: string
  disk_free_bytes: number
  disk_total_bytes: number
  current_embedding_model: string
  embedding_status: EmbeddingStatusInfo
}

export interface StorageStatsInfo {
  backend: string
  root_dir: string
  disk_total_bytes: number
  disk_used_bytes: number
  disk_free_bytes: number
  object_count: number
  objects_total_bytes: number
}

export interface OrphanFileItem {
  key: string
  size_bytes: number
  updated_at: string
}

export interface MissingFileItem {
  doc_id: string
  kb_id: string
  kb_name: string
  filename: string
  storage_key: string
  file_size: number
}

export interface EmbeddingDistributionItem {
  model: string
  dim: number
  chunk_count: number
  is_current: boolean
}

export interface StorageDiagnostics {
  storage: StorageStatsInfo
  orphan_count: number
  orphan_total_bytes: number
  orphan_files: OrphanFileItem[]
  missing_count: number
  missing_files: MissingFileItem[]
  embedding_distribution: EmbeddingDistributionItem[]
  current_embedding_model: string
  embedding_status: EmbeddingStatusInfo
  per_kb_breakdown: KnowledgeBase[]
}

export interface ChunkPreviewItem {
  index: number
  content: string
  token_count: number
  char_count: number
  metadata: Record<string, unknown>
}

export interface ChunkPreviewResponse {
  strategy: ChunkStrategy
  chunk_size: number
  chunk_overlap: number
  total_chunks: number
  total_tokens: number
  avg_tokens: number
  min_tokens: number
  max_tokens: number
  truncated: boolean
  chunks: ChunkPreviewItem[]
}

export interface RetrievalHit {
  chunk_id?: string
  kb_id: string
  kb_name: string
  doc_id: string
  source: string
  chunk_index: number
  token_count?: number
  metadata?: Record<string, unknown>
  content: string
  score: number
  vec_score: number
  lex_score: number
  vector_score?: number
  bm25_score?: number
  rrf_score: number
  rerank_score?: number | null
  match_type: string
}

export interface RetrievalTestResult {
  hits: RetrievalHit[]
  latencyMs: number
  mode: string
}

export interface RetrieveToEvalResult {
  dataset_id: string
  dataset_name: string
  created_dataset: boolean
  case_id: string
  case_count: number
}

export interface DocumentInfo {
  id: string
  kb_id?: string
  kb_name?: string
  filename: string
  size: number
  content_type: string
  file_hash?: string
  status?: string
  progress?: number
  error_message?: string
  is_enabled?: boolean
  source_type?: 'upload' | 'manual_text' | 'canvas_artifact' | string
  tags?: string[]
  version?: number
  char_count?: number
  token_count?: number
  embedding_model?: string
  embedding_dim?: number
  last_indexed_at?: string | null
  uploaded_by?: string | null
  uploader_name?: string
  uploaded_at: string
  updated_at?: string
  chunk_count: number
  duplicate_action?: 'skipped' | 'overwritten' | string | null
}

export interface DocumentChunk {
  id?: string
  index: number
  content: string
  token_count?: number
  char_count?: number
  metadata?: Record<string, unknown>
  is_enabled?: boolean
  is_edited?: boolean
  has_vector?: boolean
  embedding_dim?: number
  embedding_model?: string
  updated_at?: string
}

export interface DocumentChunksPage {
  doc_id: string
  total: number
  page: number
  page_size: number
  items: DocumentChunk[]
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
  department?: string
  tokens_30d?: number
  monthly_token_quota?: number | null
  quota_enforce?: boolean
  password_updated_at?: string | null
  last_login_at?: string | null
  created_at: string
  employee_id?: string | null
  avatar_url?: string
  phone?: string
  email?: string
  title?: string
  bio?: string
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

export interface PermissionTemplate {
  key: string
  label: string
  description: string
  permissions: string[]
}

export interface PermissionCatalog {
  groups: PermissionGroup[]
  templates?: PermissionTemplate[]
}

export interface ImportRow {
  employee_id: string
  username: string
  display_name: string
  department?: string
  phone?: string
  password: string
  monthly_token_quota?: number | null
}

export interface UserKBMembership {
  kb_id: string
  kb_name: string
  visibility: string
  role: string
  doc_count: number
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
  overridden_keys?: string[]
  updated_at?: string | null
  updated_by?: string | null
  runtime_info?: RuntimeInfo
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

export type McpCategory = 'general' | 'collaboration' | 'devtools' | 'data' | 'search' | 'custom'
export type McpAuthType = 'none' | 'bearer' | 'api_key' | 'custom_headers'

export interface McpToolAnnotations {
  title?: string
  readOnlyHint?: boolean
  destructiveHint?: boolean
  idempotentHint?: boolean
  openWorldHint?: boolean
}

export interface McpToolInfo {
  name: string
  description?: string
  input_schema?: Record<string, unknown>
  annotations?: McpToolAnnotations
}

export interface McpResourceInfo {
  uri: string
  name: string
  description?: string
  mime_type?: string
}

export interface McpPromptArgument {
  name: string
  description?: string
  required?: boolean
}

export interface McpPromptInfo {
  name: string
  description?: string
  arguments?: McpPromptArgument[]
}

export interface McpServerInfoMeta {
  name?: string
  version?: string
  protocol_version?: string
  capabilities?: string[]
}

export interface McpConflictItem {
  tool_name: string
  servers: Array<{ id: string; name: string }>
}

export interface McpServer {
  id: string
  name: string
  description: string
  transport: 'streamable_http' | 'sse'
  url: string
  headers_masked: Record<string, string>
  category?: McpCategory
  auth_type?: McpAuthType
  tool_prefix?: string
  enabled: boolean
  require_approval: boolean
  timeout_seconds: number
  latency_ms?: number
  hitl_tools?: string[]
  disabled_tools?: string[]
  cached_tools: McpToolInfo[]
  cached_resources?: McpResourceInfo[]
  cached_prompts?: McpPromptInfo[]
  server_info?: McpServerInfoMeta
  tags?: string[]
  effective_tool_count?: number
  disabled_tool_count?: number
  resource_count?: number
  prompt_count?: number
  bound_agent_count?: number
  calls_7d?: number
  conflict_tools?: string[]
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
  category?: McpCategory
  auth_type?: McpAuthType
  tool_prefix?: string
  enabled: boolean
  require_approval: boolean
  timeout_seconds: number
  hitl_tools?: string[]
  disabled_tools?: string[]
  cached_tools?: McpToolInfo[]
  cached_resources?: McpResourceInfo[]
  cached_prompts?: McpPromptInfo[]
  server_info?: McpServerInfoMeta
  tags?: string[]
}

export interface McpDraftTestPayload {
  server_id?: string | null
  name?: string
  transport: 'streamable_http' | 'sse'
  url: string
  auth_type?: McpAuthType
  headers?: Record<string, string>
  tool_prefix?: string
  timeout_seconds?: number
}

export interface McpTestResult {
  ok: boolean
  error?: string
  latency_ms?: number
  tools: McpToolInfo[]
  resources?: McpResourceInfo[]
  prompts?: McpPromptInfo[]
  server_info?: McpServerInfoMeta
  server?: McpServer
}

export interface McpBatchTestItemResult {
  server_id: string
  name: string
  ok: boolean
  latency_ms: number
  tool_count: number
  resource_count: number
  prompt_count: number
  error: string
}

export interface McpBatchTestResponse {
  total: number
  succeeded: number
  failed: number
  results: McpBatchTestItemResult[]
}

export interface McpSummaryResponse {
  total_servers: number
  enabled_servers: number
  disabled_servers: number
  connected_servers: number
  error_servers: number
  unknown_servers: number
  total_tools: number
  effective_tools: number
  disabled_tools: number
  total_resources: number
  total_prompts: number
  hitl_protected_tools: number
  conflict_count: number
  conflicts: McpConflictItem[]
  calls_7d: number
  calls_30d: number
  errors_30d: number
  avg_latency_ms: number
  enable_mcp_tools: boolean
  hitl_enforced: boolean
}

export interface McpBoundAgent {
  id: string
  name: string
  status: string
  is_default: boolean
}

export interface McpTopToolItem {
  name: string
  calls: number
  errors: number
  avg_latency_ms: number
}

export interface McpRecentCallItem {
  trace_id: string
  timestamp: string
  username: string
  tool_name: string
  duration_ms: number
  status: 'ok' | 'error'
  query_preview: string
}

export interface McpRecentAuditItem {
  id: number
  action: string
  username: string
  detail: Record<string, unknown>
  ip_address: string
  created_at: string
}

export interface McpServerDetailResponse {
  server: McpServer
  conflicts: McpConflictItem[]
  bound_agents: McpBoundAgent[]
  stats: {
    calls_7d: number
    calls_30d: number
    errors_30d: number
    success_rate: number
    avg_latency_ms: number
  }
  top_tools: McpTopToolItem[]
  recent_calls: McpRecentCallItem[]
  recent_audits: McpRecentAuditItem[]
}

export interface McpToolInvokeResponse {
  ok: boolean
  is_error: boolean
  tool_name: string
  server_id: string
  server_name: string
  duration_ms: number
  output_text: string
  content_blocks: Array<Record<string, unknown>>
  structured_content: unknown
  truncated: boolean
  error: string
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
  action_label?: string
  category?: string
  category_label?: string
  risk?: 'high' | 'medium' | 'low' | string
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

export type FolderIconKey =
  | 'folder'
  | 'briefcase'
  | 'code'
  | 'book-open'
  | 'database'
  | 'sparkles'
  | 'shield'
  | 'layers'
  | 'bookmark'
  | 'flask'
  | 'rocket'
  | 'compass'

export type FolderColorKey = 'neutral' | 'stone' | 'emerald' | 'sky' | 'amber' | 'violet' | 'rose'

export type FolderDeleteMode = 'uncategorize' | 'move_to_folder' | 'delete_conversations'

export type ConversationBulkAction = 'move' | 'archive' | 'unarchive' | 'pin' | 'unpin' | 'delete'

export interface FolderUpsertPayload {
  name: string
  description?: string
  icon?: FolderIconKey
  color?: FolderColorKey
  is_pinned?: boolean
  sort_order?: number
  default_mode?: 'agent' | 'rag' | null
  default_agent_id?: string | null
  default_kb_ids?: string[]
  system_prompt?: string
}

export interface ConversationFolder {
  id: string
  name: string
  description?: string
  icon?: FolderIconKey
  color?: FolderColorKey
  is_pinned?: boolean
  sort_order: number
  default_mode?: 'agent' | 'rag' | null
  default_agent_id?: string | null
  default_agent_name?: string
  default_kb_ids?: string[]
  system_prompt?: string
  has_instructions?: boolean
  conversation_count?: number
  archived_count?: number
  pinned_count?: number
  latest_activity_at?: string | null
  created_at: string
  updated_at: string
}

export interface ConversationSearchHit {
  conversation_id: string
  title: string
  folder_id?: string | null
  folder_name?: string
  is_pinned: boolean
  is_archived: boolean
  match_type: 'title' | 'message'
  snippet: string
  matched_role?: string
  updated_at: string
}

export interface ArtifactVersion {
  id: number
  version: number
  label: string
  author: string
  content_html: string
  content_markdown: string
  created_at: string
}

export interface CanvasArtifact {
  id: string
  conversation_id?: string | null
  title: string
  content_html: string
  content_markdown: string
  active_version: number
  kb_saved_doc_id?: string | null
  created_at: string
  updated_at: string
  versions: ArtifactVersion[]
}

export interface PromptModelConfig {
  model: string
  format: 'text' | 'json_object' | 'json_schema'
  json_schema?: Record<string, unknown> | null
  tool_choice: string
  temperature: number
  max_tokens: number
  top_p: number
  presence_penalty?: number
  frequency_penalty?: number
  store: boolean
}

export type PromptVariableType = 'string' | 'text' | 'number' | 'enum' | 'boolean' | 'json'

export interface PromptVariableSpec {
  name: string
  label: string
  type: PromptVariableType
  required: boolean
  default: string
  description: string
  options: string[]
}

export interface PromptTestCase {
  id: string
  name: string
  message: string
  variable_values: Record<string, string>
  expected: string
  kb_ids: string[]
}

export interface PromptBoundAgent {
  id: string
  name: string
  status: string
}

export interface PromptToolBinding {
  id: string
  type: 'kb' | 'web' | 'mcp'
  name: string
  description: string
}

export interface PromptVersionItem {
  id: number
  version: number
  version_tag?: string
  status: string
  author_id?: string | null
  author: string
  note: string
  system_message: string
  user_template?: string
  variables: string[]
  variable_schema?: PromptVariableSpec[]
  variable_values?: Record<string, string>
  model_config: Partial<PromptModelConfig>
  default_kb_ids?: string[]
  tags?: string[]
  tools: PromptToolBinding[]
  saved_at: string
}

export interface PromptTemplate {
  id: string
  name: string
  category: string
  description: string
  owner_id?: string | null
  author: string
  visibility: 'workspace' | 'department' | 'private' | string
  allowed_departments?: string[]
  tags?: string[]
  is_pinned?: boolean
  status: 'draft' | 'published' | 'archived' | string
  current_version: number
  version_count?: number
  system_message: string
  user_template?: string
  variables: string[]
  variable_schema?: PromptVariableSpec[]
  variable_values: Record<string, string>
  model_config: PromptModelConfig
  default_kb_ids?: string[]
  test_cases?: PromptTestCase[]
  tools: PromptToolBinding[]
  published_at?: string | null
  updated_at: string
  created_at: string
  versions: PromptVersionItem[]
  bound_agent_count?: number
  bound_agents?: PromptBoundAgent[]
  eval_run_count?: number
  calls_7d?: number
  tokens_7d?: number
  avg_latency_ms?: number
  can_edit?: boolean
  can_delete?: boolean
  can_publish_shared?: boolean
}

export interface PromptsSummary {
  total: number
  published: number
  draft: number
  archived: number
  private_count: number
  shared_count: number
  calls_7d: number
  tokens_7d: number
  bound_agents_total: number
}

export interface PromptModelOption {
  id: string
  display_name: string
  provider: string
  input_price_per_m: number
  output_price_per_m: number
  is_default: boolean
}

export interface PromptStarterTemplate {
  id: string
  name: string
  category: string
  description: string
  tags: string[]
  system_message: string
  user_template: string
  variable_schema: PromptVariableSpec[]
  variable_values: Record<string, string>
  model_config: Partial<PromptModelConfig>
  test_cases: PromptTestCase[]
}

export interface PromptOptimizeGoal {
  key: 'guardrails' | 'concise' | 'structured' | 'few_shot' | 'rag_citation' | 'custom'
  label: string
  description: string
}

export interface PromptsMeta {
  default_model: string
  llm_provider: string
  llm_configured: boolean
  can_manage_shared: boolean
  recommended_models: PromptModelOption[]
  categories: string[]
  departments: string[]
  starter_templates: PromptStarterTemplate[]
  optimize_goals: PromptOptimizeGoal[]
}

export interface PromptDiffLine {
  type: 'context' | 'add' | 'remove' | 'hunk'
  text: string
}

export interface PromptDiffResult {
  from_version: string
  to_version: string
  from_label: string
  to_label: string
  system_diff_lines: PromptDiffLine[]
  user_diff_lines: PromptDiffLine[]
  added_lines: number
  removed_lines: number
  config_changes: { field: string; before: unknown; after: unknown }[]
  variable_changes: { added: string[]; removed: string[] }
  kb_changes: { added: string[]; removed: string[] }
}

export interface PromptDetailResponse {
  prompt: PromptTemplate
  versions: PromptVersionItem[]
  bound_agents: PromptBoundAgent[]
  recent_eval_runs: {
    id: string
    name: string
    dataset_name: string
    status: string
    pass_rate_a: number
    pass_rate_b: number
    avg_score_a: number
    avg_score_b: number
    created_at: string
  }[]
  metrics_7d: {
    calls_7d: number
    tokens_7d: number
    errors_7d: number
    avg_latency_ms: number
    p95_latency_ms: number
    cost_usd_7d: number
    daily: { date: string; calls: number; tokens: number; errors: number }[]
  }
}

export interface PromptRenderPreview {
  rendered_system: string
  rendered_user: string
  effective_user_message: string
  merged_variables: Record<string, string>
  missing_required: string[]
  unresolved_variables: string[]
  estimated_tokens: number
}

export interface PromptOptimizeResult {
  prompt_id: string
  goal?: string
  suggestions: string[]
  diff_preview: string
  diff_lines?: PromptDiffLine[]
  added_lines?: number
  removed_lines?: number
  estimated_token_delta?: number
  optimized_system_message: string
  optimized_user_template?: string
}

export interface PromptValidationResult {
  valid: boolean
  format: string
  errors: string[]
  parsed_preview?: string
}

export interface PromptPlaygroundSource {
  index: number
  source: string
  kb_name?: string
  chunk_index: number
  score: number
  content: string
}

export interface PromptToEvalResult {
  dataset_id: string
  dataset_name: string
  created_dataset: boolean
  case_id: string
  case_count: number
}

export type AgentIconKey =
  | 'bot'
  | 'sparkles'
  | 'book-open'
  | 'code'
  | 'shield'
  | 'database'
  | 'briefcase'
  | 'cpu'
  | 'globe'
  | 'scale'
  | 'wrench'
  | 'compass'

export type AgentColorKey = 'neutral' | 'stone' | 'emerald' | 'sky' | 'amber' | 'violet' | 'rose'
export type AgentStatus = 'active' | 'draft' | 'disabled'
export type AgentVisibility = 'public' | 'department' | 'private'

export interface AgentProfile {
  id: string
  name: string
  role_label: string
  description: string
  icon?: AgentIconKey | string
  color?: AgentColorKey | string
  category?: string
  tags?: string[]
  model: string
  temperature: number
  max_tokens?: number | null
  max_rounds: number
  retrieval_mode: 'hybrid' | 'vector' | 'keyword' | string
  top_k: number
  rrf_k: number
  vector_weight?: number
  score_threshold?: number
  use_rerank: boolean
  rerank_model?: string
  system_prompt: string
  strict_citation?: boolean
  welcome_message?: string
  starter_prompts?: string[]
  prompt_template_id?: string | null
  kb_ids: string[]
  kb_names?: string[]
  mcp_ids: string[]
  mcp_names?: string[]
  tools?: string[]
  hitl_tools?: string[]
  visibility?: AgentVisibility | string
  visibility_label?: string
  allowed_departments?: string[]
  require_hitl: boolean
  status: AgentStatus | string
  status_label?: string
  current_version?: number
  version_count?: number
  published_at?: string | null
  is_default: boolean
  created_by?: string | null
  calls_7d?: number
  tokens_7d?: number
  avg_latency_ms_7d?: number
  created_at: string
  updated_at: string
}

export interface AgentVersionItem {
  id: number
  agent_id: string
  version: number
  status: string
  author_id?: string | null
  author_name: string
  note: string
  snapshot: Record<string, unknown>
  summary: {
    model: string
    temperature?: number
    kb_count: number
    mcp_count: number
    tool_count: number
    hitl_count: number
  }
  created_at: string
}

export interface AgentBuiltinToolMeta {
  id: string
  name: string
  description: string
  config_key: string
  globally_enabled: boolean
}

export interface AgentTemplateItem {
  id: string
  name: string
  category: string
  role_label: string
  icon: AgentIconKey | string
  color: AgentColorKey | string
  description: string
  temperature: number
  max_rounds: number
  retrieval_mode: 'hybrid' | 'vector' | 'keyword' | string
  top_k: number
  vector_weight: number
  rrf_k: number
  score_threshold: number
  use_rerank: boolean
  strict_citation: boolean
  tools: string[]
  hitl_tools: string[]
  system_prompt: string
  welcome_message: string
  starter_prompts: string[]
}

export interface AgentMetaResponse {
  builtin_tools: AgentBuiltinToolMeta[]
  templates: AgentTemplateItem[]
  categories: string[]
  icons: string[]
  colors: string[]
  departments: string[]
  default_model: string
  llm_provider: string
  rerank_provider: string
  rerank_model: string
  enable_mcp_tools: boolean
  global_enable_hitl: boolean
  workspace_hitl_enforced: boolean
}

export interface AgentListParams {
  scope?: 'auto' | 'manage' | 'available'
  status?: string
  category?: string
  visibility?: string
  q?: string
}

export interface AgentListSummary {
  total: number
  active: number
  draft: number
  disabled: number
  hitl_enabled: number
  calls_7d: number
  tokens_7d: number
}

export interface AgentListResponse {
  items: AgentProfile[]
  summary?: AgentListSummary
}

export interface AgentPublishResponse {
  agent: AgentProfile
  version: AgentVersionItem
}

export interface AgentImportResponse {
  agent: AgentProfile
  warnings: string[]
}

export interface AgentDetailResponse {
  agent: AgentProfile
  versions: AgentVersionItem[]
  metrics_7d: {
    calls: number
    total_tokens: number
    avg_latency_ms: number
    p95_latency_ms: number
    error_count: number
    error_rate: number
    daily: { date: string; calls: number; tokens: number; errors: number }[]
  }
  bindings: {
    folder_count: number
    conversation_count: number
    eval_run_count: number
  }
}

export interface AgentPlaygroundRequest {
  message: string
  session_id?: string
  mode?: 'agent' | 'rag'
  kb_ids?: string[]
  draft_override?: Record<string, unknown> | null
  history?: { role: string; content: string }[]
}

export interface AgentPlaygroundResumeRequest {
  session_id: string
  approved: boolean
  reason?: string
  kb_ids?: string[]
  draft_override?: Record<string, unknown> | null
}

export interface ApiScopeMeta {
  key: string
  group: string
  group_label: string
  label: string
  description: string
  risk: 'low' | 'medium' | 'high' | string
  personal_allowed: boolean
}

export interface ApiKeyPreset {
  key: string
  label: string
  description: string
  scopes: string[]
  recommended_rpm: number
  personal_allowed: boolean
}

export interface ApiKeyScopesResponse {
  scopes: ApiScopeMeta[]
  presets: ApiKeyPreset[]
  personal_allowed_scopes: string[]
  personal_max_active_keys: number
  personal_max_rpm: number
  expiring_soon_days: number
}

export type ApiKeyEffectiveStatus = 'active' | 'expiring_soon' | 'expired' | 'disabled' | 'revoked'

export interface ApiKeyKbRef {
  id: string
  name: string
}

export interface ApiKeyItem {
  id: string
  user_id?: string
  name: string
  description?: string
  owner_type?: 'workspace' | 'personal' | string
  key_prefix: string
  scopes: string[]
  rate_limit_rpm: number
  monthly_token_quota?: number | null
  allowed_ips?: string[]
  allowed_kb_ids?: string[]
  allowed_kb_names?: ApiKeyKbRef[]
  allowed_models?: string[]
  status: 'active' | 'disabled' | 'revoked' | string
  effective_status?: ApiKeyEffectiveStatus | string
  days_until_expiry?: number | null
  created_by: string
  expires_at?: string | null
  last_used_at?: string | null
  last_used_ip?: string
  request_count?: number
  rotated_from_id?: string | null
  rotated_from_prefix?: string | null
  revoked_at?: string | null
  created_at: string
  updated_at?: string
  requests_7d?: number
  tokens_7d?: number
  errors_7d?: number
  tokens_30d?: number
  quota_percent?: number | null
  raw_key?: string
}

export interface ApiKeyStatsSummary {
  total: number
  active: number
  expiring_soon: number
  expired: number
  disabled: number
  revoked: number
  workspace_count: number
  personal_count: number
  requests_7d: number
  tokens_7d: number
}

export interface ApiKeysPageResponse {
  items: ApiKeyItem[]
  total: number
  page: number
  page_size: number
  stats: ApiKeyStatsSummary
}

export interface ApiKeyDailyPoint {
  date: string
  full_date: string
  requests: number
  tokens: number
  input_tokens: number
  output_tokens: number
  errors: number
}

export interface ApiKeyTraceBrief {
  id: string
  timestamp: string
  mode: string
  model: string
  status: string
  total_tokens: number
  latency_ms: number
  query_preview: string
  error_message: string
}

export interface ApiKeyAuditBrief {
  id: number
  username: string
  action: string
  detail: Record<string, unknown>
  ip_address: string
  created_at: string
}

export interface ApiKeyDetailResponse {
  key: ApiKeyItem
  usage_summary: {
    days: number
    requests: number
    tokens: number
    input_tokens: number
    output_tokens: number
    errors: number
    error_rate: number
    avg_latency_ms: number
    cost_usd: number
  }
  daily: ApiKeyDailyPoint[]
  recent_traces: ApiKeyTraceBrief[]
  audit_logs: ApiKeyAuditBrief[]
}

export interface ApiKeyRotateResponse {
  new_key: ApiKeyItem
  old_key: ApiKeyItem
  grace_period_hours: number
}

export interface ApiKeyVerifyCheck {
  name: string
  status: 'ok' | 'warn' | 'error' | string
  message: string
}

export interface ApiKeyVerifyResponse {
  ok: boolean
  checked_at: string
  checks: ApiKeyVerifyCheck[]
  rate_limit: {
    limit: number
    used: number
    remaining: number
    reset_at: number
  }
  quota: {
    tokens_30d: number
    monthly_token_quota: number | null
    percent: number | null
  }
  effective_kb_count: number
}

export interface ApiKeyCreatePayload {
  name: string
  description?: string
  owner_type?: 'workspace' | 'personal'
  scopes: string[]
  rate_limit_rpm?: number
  monthly_token_quota?: number | null
  expires_at?: string | null
  expires_in_days?: number | null
  allowed_ips?: string[]
  allowed_kb_ids?: string[]
  allowed_models?: string[]
}

export interface ApiKeyUpdatePayload {
  name?: string
  description?: string
  scopes?: string[]
  rate_limit_rpm?: number
  monthly_token_quota?: number | null
  clear_monthly_token_quota?: boolean
  expires_at?: string | null
  expires_in_days?: number | null
  clear_expires_at?: boolean
  allowed_ips?: string[]
  allowed_kb_ids?: string[]
  allowed_models?: string[]
}

export interface BackgroundJobItem {
  id: string
  job_type: 'doc_ingest' | 'embedding_reindex' | 'eval_run' | string
  name: string
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled' | string
  progress: number
  processed: number
  total: number
  target_id: string
  triggered_by: string
  logs: string[]
  error_message: string
  retry_count?: number
  cancel_requested?: boolean
  metadata?: Record<string, unknown>
  duration_label: string
  started_at?: string | null
  finished_at?: string | null
  created_at: string
  updated_at?: string
}

export interface JobsStatsSummary {
  total: number
  queued: number
  running: number
  active: number
  completed: number
  failed: number
  cancelled: number
  success_rate: number
  avg_duration_seconds: number
  by_type: Record<string, number>
}

export interface JobsPageResponse {
  items: BackgroundJobItem[]
  total: number
  page: number
  page_size: number
  stats: JobsStatsSummary
}

export interface WorkerNodeInfo {
  node_id: string
  service: string
  hostname: string
  pid: number
  started_at?: string
  uptime_seconds: number
  active_tasks: number
  completed_tasks: number
  failed_tasks: number
  ts: number
}

export interface WorkerDiagnosticsResponse {
  broker_mode: 'in_memory' | 'redis_streams' | string
  worker_alive: boolean
  nodes: WorkerNodeInfo[]
  queued_count: number
  running_count: number
  stale_running_count: number
  checked_at: string
}

export interface JobSSEEvent {
  event: 'connected' | 'job_update' | 'heartbeat' | string
  data: unknown
}

export interface EvalCaseSpec {
  id?: string
  category: string
  input: string
  expected: string
  context_hint?: string
  tags?: string[]
}

export interface EvalDataset {
  id: string
  name: string
  description: string
  tags?: string[]
  default_kb_ids?: string[]
  case_count: number
  cases: EvalCaseSpec[]
  run_count?: number
  latest_run_at?: string | null
  created_by: string
  created_at: string
  updated_at: string
}

export interface EvalDatasetImportError {
  line: number
  reason: string
}

export interface EvalDatasetImportResult {
  dataset: EvalDataset
  imported_count: number
  skipped_count: number
  errors: EvalDatasetImportError[]
}

export interface EvalDatasetGenerateResult {
  cases: EvalCaseSpec[]
  mode: 'live' | 'simulated' | string
  sources_used: string[]
}

export interface EvalDatasetTemplate {
  name: string
  description: string
  tags: string[]
  cases: EvalCaseSpec[]
}

export interface EvalSideConfig {
  target_type: 'prompt' | 'agent' | 'custom' | string
  prompt_id?: string | null
  prompt_version?: number | null
  prompt_name?: string
  agent_id?: string | null
  agent_name?: string
  system_prompt?: string
  model?: string
  temperature?: number | null
  kb_ids?: string[]
  kb_names?: string[]
  retrieval_mode?: 'none' | 'hybrid' | 'vector' | 'keyword' | string
  top_k?: number
  use_rerank?: boolean
}

export interface EvalJudgeConfig {
  model?: string
  pass_threshold?: number
  max_cases?: number
  concurrency?: number
  custom_rubric?: string
  swap_positions?: boolean
}

export interface EvalCaseSource {
  source: string
  score: number
  match_type: string
  snippet: string
}

export interface EvalHumanReview {
  score_a: number
  score_b: number
  winner: 'baseline' | 'candidate' | 'tie' | string
  note: string
  reviewer: string
  reviewed_at: string
}

export interface EvalMetricAxis {
  label: string
  baseline: number
  candidate: number
}

export interface EvalCaseResult {
  id: string
  category: string
  input: string
  expected: string
  context_hint?: string
  status?: 'completed' | 'failed' | string
  error?: string
  output_a: string
  output_b: string
  latency_a?: number
  latency_b?: number
  sources_a?: EvalCaseSource[]
  sources_b?: EvalCaseSource[]
  score_a: number
  score_b: number
  judge_score_a?: number
  judge_score_b?: number
  groundedness_a?: number
  groundedness_b?: number
  passed_a?: boolean
  passed_b?: boolean
  winner?: 'baseline' | 'candidate' | 'tie' | 'error' | string
  swapped_position?: boolean
  axes?: Record<string, number>
  prompt_tokens?: number
  completion_tokens?: number
  est_cost_usd_micros?: number
  rationale: string
  human_review?: EvalHumanReview | null
}

export interface EvalCategoryBreakdown {
  category: string
  count: number
  valid_count: number
  failed_count: number
  avg_score_a: number
  avg_score_b: number
  wins_a: number
  wins_b: number
  ties: number
}

export interface EvalRunSummary {
  total_cases?: number
  valid_cases?: number
  failed_cases?: number
  wins_a?: number
  wins_b?: number
  ties?: number
  passed_a?: number
  passed_b?: number
  reviewed_cases?: number
  total_prompt_tokens?: number
  total_completion_tokens?: number
  est_cost_usd?: number
  pass_threshold?: number
  category_breakdown?: EvalCategoryBreakdown[]
}

export interface EvalRunItem {
  id: string
  name: string
  dataset_id?: string | null
  dataset_name: string
  baseline_label: string
  candidate_label: string
  baseline_prompt_id?: string | null
  candidate_prompt_id?: string | null
  baseline_config?: EvalSideConfig
  candidate_config?: EvalSideConfig
  judge_config?: EvalJudgeConfig
  execution_mode?: 'live' | 'simulated' | string
  status: 'queued' | 'running' | 'completed' | 'partial_failed' | 'failed' | 'cancelled' | string
  progress?: number
  processed_cases?: number
  total_cases?: number
  pass_rate_a: number
  pass_rate_b: number
  avg_score_a?: number
  avg_score_b?: number
  avg_latency_a: number
  avg_latency_b: number
  metrics: EvalMetricAxis[]
  cases: EvalCaseResult[]
  summary?: EvalRunSummary
  error_message?: string
  created_by: string
  started_at?: string | null
  created_at: string
  finished_at?: string | null
}

export interface EvalProgressPayload {
  run_id: string
  status: string
  execution_mode: string
  progress: number
  processed_cases: number
  total_cases: number
  pass_rate_a: number
  pass_rate_b: number
  avg_score_a: number
  avg_score_b: number
  error_message: string
  done: boolean
}

export interface EvalSSEEvent {
  event: 'progress' | 'done' | string
  data: EvalProgressPayload
}

export interface UsageDailyPoint {
  date: string
  full_date?: string
  input_tokens: number
  output_tokens: number
  total_tokens?: number
  cost_usd: number
  ttft_ms: number
  p95_ms?: number
  requests: number
  ok_requests?: number
  error_requests?: number
  error_rate?: number
}

export interface UsageByModelItem {
  name: string
  tokens: number
  input_tokens?: number
  output_tokens?: number
  requests: number
  error_count?: number
  error_rate?: number
  avg_ttft_ms?: number
  p95_ms?: number
  cost_usd: number
  share_pct?: number
  pricing_source?: 'custom' | 'builtin' | 'default' | string
  input_price_per_m?: number
  output_price_per_m?: number
}

export interface UsageByUserItem {
  user_id?: string | null
  username: string
  display_name: string
  department: string
  role?: string
  is_active?: boolean
  last_active_at: string
  requests: number
  input_tokens?: number
  output_tokens?: number
  total_tokens: number
  avg_latency_ms: number
  cost_usd: number
  tokens_30d?: number
  cost_usd_30d?: number
  monthly_token_quota?: number | null
  quota_enforce?: boolean
  quota_percent?: number | null
  quota_status?: QuotaHealthStatus | string
}

export type QuotaHealthStatus = 'normal' | 'warning' | 'exceeded' | 'unlimited'

export interface UsageComparison {
  prev_total_tokens: number
  prev_total_requests: number
  prev_total_cost_usd: number
  prev_avg_ttft_ms: number
  tokens_delta_pct: number | null
  requests_delta_pct: number | null
  cost_delta_pct: number | null
  ttft_delta_pct: number | null
}

export interface UsageByModeItem {
  mode: string
  label: string
  tokens: number
  requests: number
  cost_usd: number
  share_pct: number
  error_rate: number
}

export interface UsageBySourceItem {
  source: 'web' | 'api_key' | string
  label: string
  tokens: number
  requests: number
  cost_usd: number
  share_pct: number
}

export interface UsageByDepartmentItem {
  department: string
  member_count: number
  active_members: number
  tokens: number
  requests: number
  cost_usd: number
  share_pct: number
  avg_tokens_per_member: number
  monthly_token_quota: number | null
  monthly_budget_usd: number | null
  quota_enforce: boolean
  alert_threshold: number
  quota_percent: number | null
  budget_percent: number | null
  quota_status: QuotaHealthStatus | string
}

export interface UsageByApiKeyItem {
  api_key_id: string
  name: string
  key_prefix: string
  owner_type: 'workspace' | 'personal' | string
  status: string
  tokens: number
  requests: number
  cost_usd: number
  tokens_30d: number
  monthly_token_quota: number | null
  quota_percent: number | null
  quota_status: QuotaHealthStatus | string
}

export interface UsageFiltersMeta {
  models: string[]
  modes: Array<{ key: string; label: string }>
  departments: string[]
}

export interface UsageAnalyticsParams {
  days?: number
  start_date?: string
  end_date?: string
  model?: string
  mode?: string
  source?: '' | 'web' | 'api_key' | string
  department?: string
  username?: string
}

export interface UsageStatsResponse {
  days: number
  start_date?: string
  end_date?: string
  total_tokens: number
  total_input_tokens: number
  total_output_tokens: number
  total_requests: number
  ok_requests?: number
  error_requests?: number
  interrupted_requests?: number
  success_rate?: number
  avg_ttft_ms: number
  p95_latency_ms?: number
  total_cost_usd: number
  avg_cost_per_request_usd?: number
  comparison?: UsageComparison
  daily: UsageDailyPoint[]
  by_model: UsageByModelItem[]
  by_mode?: UsageByModeItem[]
  by_source?: UsageBySourceItem[]
  by_department?: UsageByDepartmentItem[]
  by_user: UsageByUserItem[]
  by_api_key?: UsageByApiKeyItem[]
  filters_meta?: UsageFiltersMeta
}

export interface WorkspaceQuotaState {
  id: string
  name: string
  slug: string
  used_tokens_30d: number
  monthly_token_quota: number
  token_percent: number
  used_cost_usd_30d: number
  monthly_budget_usd: number | null
  budget_percent: number | null
  quota_enforce: boolean
  alert_threshold: number
  status: QuotaHealthStatus | string
}

export interface QuotaForecast {
  basis_days: number
  avg_daily_tokens: number
  avg_daily_cost_usd: number
  projected_30d_tokens: number
  projected_30d_cost_usd: number
  days_to_token_exhaustion: number | null
  days_to_budget_exhaustion: number | null
}

export interface DepartmentQuotaItem {
  id: string | null
  department: string
  member_count: number
  requests_30d: number
  used_tokens_30d: number
  used_cost_usd_30d: number
  monthly_token_quota: number | null
  monthly_budget_usd: number | null
  quota_enforce: boolean
  alert_threshold: number
  note: string
  updated_by: string
  updated_at: string
  token_percent: number | null
  budget_percent: number | null
  token_ratio: number | null
  budget_ratio: number | null
  status: QuotaHealthStatus | string
  has_policy: boolean
}

export interface MemberQuotaItem {
  id: string
  username: string
  display_name: string
  department: string
  role: string
  is_active: boolean
  requests_30d: number
  used_tokens_30d: number
  used_cost_usd_30d: number
  monthly_token_quota: number | null
  quota_enforce: boolean
  percent: number | null
  status: QuotaHealthStatus | string
}

export interface ApiKeyQuotaItem {
  id: string
  name: string
  key_prefix: string
  owner_type: 'workspace' | 'personal' | string
  status: string
  rate_limit_rpm: number
  requests_30d: number
  used_tokens_30d: number
  used_cost_usd_30d: number
  monthly_token_quota: number | null
  percent: number | null
  quota_status: QuotaHealthStatus | string
}

export interface QuotaGovernanceResponse {
  workspace: WorkspaceQuotaState
  forecast: QuotaForecast
  summary: {
    warning_count: number
    exceeded_count: number
    enforced_count: number
    configured_departments: number
    configured_members: number
    configured_api_keys: number
  }
  departments: DepartmentQuotaItem[]
  members: MemberQuotaItem[]
  api_keys: ApiKeyQuotaItem[]
}

export interface ModelPricingItem {
  key: string
  rule_id: string | null
  model_pattern: string
  display_name: string
  provider: string
  input_price_per_m: number
  output_price_per_m: number
  enabled: boolean
  source: 'custom' | 'builtin' | 'default' | string
  is_override: boolean
  matched_pattern?: string
  observed_only?: boolean
  updated_by: string
  updated_at: string
  tokens_30d: number
  requests_30d: number
  cost_usd_30d: number
}

export interface ModelPricingResponse {
  fallback: {
    input_price_per_m: number
    output_price_per_m: number
  }
  custom_count: number
  builtin_count: number
  items: ModelPricingItem[]
}

export interface CostRecalculatePayload {
  days?: number | null
  model?: string
  dry_run?: boolean
}

export interface CostRecalculateResponse {
  matched_rows: number
  updated_rows: number
  previous_cost_usd: number
  new_cost_usd: number
  delta_cost_usd: number
  dry_run: boolean
  days: number | null
  model: string
}

export interface TraceSpan {
  step?: number
  action?: string
  name: string
  source?: string
  server_name?: string
  input?: string
  output?: string
  startMs?: number
  durationMs?: number
  start_ms?: number
  duration_ms?: number
  meta?: string
}

export interface TraceSourceItem {
  source: string
  kb_name?: string
  chunk_index?: number
  score?: number
  content?: string
}

export interface TraceItem {
  id: string
  raw_id: number
  timestamp: string
  username: string
  conversation_id?: string | null
  agent_id?: string | null
  agent_name?: string | null
  prompt_id?: string | null
  api_key_id?: string | null
  api_key_name?: string | null
  api_key_prefix?: string | null
  request_id?: string
  mode: string
  provider?: string
  model: string
  status: 'ok' | 'interrupted' | 'error' | string
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  cost_usd?: number
  ttft_ms: number
  latency_ms: number
  tool_calls_count: number
  span_count?: number
  query_preview: string
  response_preview?: string
  error_message: string
  spans?: TraceSpan[]
  sources?: TraceSourceItem[]
  trace_detail: {
    spans?: TraceSpan[]
    [key: string]: unknown
  }
}

export interface TracesStatsSummary {
  total: number
  ok_count: number
  error_count: number
  interrupted_count: number
  slow_count: number
  api_key_count: number
  success_rate: number
  avg_latency_ms: number
  p95_latency_ms: number
  total_tokens: number
  total_cost_usd: number
}

export interface TracesPageResponse {
  total: number
  page: number
  page_size: number
  items: TraceItem[]
  stats: TracesStatsSummary
}

export interface TraceDetailResponse {
  trace: TraceItem
  prompt_name: string
  conversation_title: string
  related_traces: TraceItem[]
  correlated_audits: AuditLogItem[]
}

export interface AuditStatsSummary {
  total: number
  high_risk: number
  medium_risk: number
  low_risk: number
  unique_users: number
  unique_ips: number
  by_category: Record<string, number>
}

export interface AuditLogsPageResponse {
  total: number
  page: number
  page_size: number
  items: AuditLogItem[]
  stats: AuditStatsSummary
}

export interface AuditLogDetailResponse {
  log: AuditLogItem
  correlated_audits: AuditLogItem[]
  correlated_traces: TraceItem[]
}

export interface TelemetryMetaResponse {
  models: string[]
  modes: Array<{ key: string; label: string }>
  audit_categories: Array<{ key: string; label: string }>
  resource_types: string[]
  slow_threshold_ms: number
}

export interface TelemetrySSEEvent {
  event: 'connected' | 'trace_created' | 'audit_created' | 'heartbeat' | string
  data: unknown
}

export interface TraceToEvalCasePayload {
  dataset_id?: string | null
  new_dataset_name?: string
  category?: string
  input?: string
  expected?: string
  context_hint?: string
  tags?: string[]
}

export interface TraceToEvalCaseResponse {
  dataset_id: string
  dataset_name: string
  case: EvalCaseSpec
  case_count: number
  created_dataset: boolean
}

export interface AuditCleanupPayload {
  target: 'traces' | 'audit_logs' | 'both'
  older_than_days: number
  status_filter?: 'all' | 'error_only'
}

export interface AuditCleanupResponse {
  target: string
  older_than_days: number
  cutoff: string
  deleted_traces: number
  deleted_audits: number
}

export interface WorkspaceItem {
  id: string
  name: string
  slug: string
  monthly_token_quota: number
  quota_enforce?: boolean
  monthly_budget_usd?: number | null
  quota_alert_threshold?: number
  sso_conflict_enabled: boolean
  fernet_mask_enabled: boolean
  hitl_enforced: boolean
  is_default: boolean
  created_at: string
  updated_at: string
}

export interface WorkspaceQuota {
  used_tokens_30d: number
  monthly_token_quota: number
  percent: number
  used_cost_usd_30d?: number
  monthly_budget_usd?: number | null
  budget_percent?: number | null
  quota_enforce?: boolean
  alert_threshold?: number
}

export interface PersonalQuota {
  used_tokens_30d: number
  monthly_token_quota: number | null
  quota_enforce: boolean
  percent: number | null
  alert_threshold?: number
}

export interface WorkspacesPayload {
  active_workspace_id: string
  items: WorkspaceItem[]
  quota: WorkspaceQuota
  personal_quota?: PersonalQuota
}

export type ThemeMode = 'system' | 'light' | 'dark'
export type SendShortcut = 'enter' | 'ctrl_enter'
export type AiReplyStyle = 'balanced' | 'concise' | 'detailed' | 'structured'
export type AiReplyLanguage = 'auto' | 'zh-CN' | 'en'

export interface UserPreferences {
  theme_mode?: ThemeMode
  default_chat_mode?: 'agent' | 'rag'
  send_shortcut?: SendShortcut
  auto_create_canvas?: boolean
  active_workspace_id?: string
  ai_reply_style?: AiReplyStyle
  ai_reply_language?: AiReplyLanguage
  ai_custom_instructions?: string
  memory_auto_extract?: boolean
  default_agent_id?: string | null
  default_model?: string | null
  [key: string]: unknown
}

export interface SecurityChecklistItem {
  key: string
  label: string
  ok: boolean
  hint: string
}

export interface ProfileQuotaItem {
  used_tokens_30d: number
  used_cost_usd_30d: number
  monthly_token_quota: number | null
  monthly_budget_usd?: number | null
  percent: number | null
  quota_enforce: boolean
  alert_threshold?: number
  status: 'unlimited' | 'normal' | 'warning' | 'exceeded' | string
  department?: string
  workspace_id?: string
  workspace_name?: string
}

export interface ProfileAssetsSummary {
  conversation_count: number
  message_count: number
  fact_count: number
  summary_count: number
  folder_count: number
  artifact_count: number
  prompt_count: number
  personal_api_key_count: number
  personal_api_key_active_count: number
  kb_count: number
}

export interface ProfileOverview {
  user: UserInfo
  security: {
    password_updated_at: string | null
    using_default_password: boolean
    active_sessions_count: number
    sso_conflict_enabled: boolean
    last_login_ip: string
    security_score: number
    checklist: SecurityChecklistItem[]
  }
  quota: {
    personal: ProfileQuotaItem
    department: ProfileQuotaItem
    workspace: ProfileQuotaItem
  }
  assets: ProfileAssetsSummary
  knowledge_bases: UserKBMembership[]
  permission_groups: PermissionGroup[]
  is_all_permissions: boolean
  runtime_limits: {
    max_avatar_size_mb: number
  }
}

export interface ProfileUsageDailyPoint {
  date: string
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  requests: number
  cost_usd: number
}

export interface ProfileUsageModelItem {
  model: string
  total_tokens: number
  requests: number
  cost_usd: number
  share_pct: number
}

export interface ProfileUsageModeItem {
  mode: string
  label: string
  total_tokens: number
  requests: number
}

export interface ProfileUsageAnalytics {
  days: number
  summary: {
    total_tokens: number
    prompt_tokens: number
    completion_tokens: number
    requests: number
    error_count: number
    error_rate: number
    cost_usd: number
    avg_latency_ms: number
    avg_ttft_ms: number
    prev_total_tokens: number
    delta_tokens_pct: number | null
  }
  daily: ProfileUsageDailyPoint[]
  by_model: ProfileUsageModelItem[]
  by_mode: ProfileUsageModeItem[]
}

export interface PersonalSecurityLogItem {
  id: number
  user_id?: string | null
  username: string
  action: string
  action_label: string
  category: string
  category_label: string
  risk: 'low' | 'medium' | 'high' | string
  resource_type: string
  resource_id: string
  detail: Record<string, unknown>
  ip_address: string
  request_id: string
  created_at: string
}

export interface UserSessionItem {
  id: string
  ip_address: string
  user_agent: string
  created_at: string
  expires_at: string
  is_revoked: boolean
  is_current: boolean
  status: 'active' | 'replaced' | 'revoked' | 'expired' | string
}

export interface RuntimeInfo {
  app_version: string
  environment: string
  database_engine: string
  redis_mode: string
  taskiq_mode: string
  storage_backend: string
  max_upload_size_mb: number
  max_avatar_size_mb: number
  access_token_expire_minutes: number
  refresh_token_expire_days: number
  encryption_key_dedicated: boolean
  fernet_encryption_active: boolean
  searxng_url: string
  hf_endpoint: string
  otel_enabled: boolean
  otel_service_name: string
  langsmith_tracing: boolean
}

export interface LlmTestResult {
  ok: boolean
  provider: string
  model: string
  latency_ms: number
  reply_preview: string
  error: string
}

export interface ConfigAuditItem {
  id: number
  username: string
  action: string
  resource_type: string
  resource_id: string
  detail: Record<string, unknown>
  ip_address: string
  created_at: string
}

export interface PublicLoginConfig {
  app_name: string
  app_version: string
  workspace_name: string
  sso_conflict_enabled: boolean
  supported_identifiers: string[]
  access_token_expire_minutes: number
  refresh_token_expire_days: number
  login_max_attempts: number
  login_lockout_seconds: number
  password_min_length: number
  password_max_length: number
}

export interface ActiveSessionSummary {
  device_label: string
  ip_masked: string
  logged_in_at: string
}

export type LoginReason = 'expired' | 'revoked' | 'logout'
