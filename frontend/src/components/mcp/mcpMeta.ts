import type { McpAuthType, McpCategory } from '@/types'

export interface McpCategoryOption {
  value: McpCategory
  label: string
}

export interface McpAuthOption {
  value: McpAuthType
  label: string
  hint: string
}

export interface McpStarterPreset {
  key: string
  label: string
  name: string
  description: string
  category: McpCategory
  transport: 'streamable_http' | 'sse'
  auth_type: McpAuthType
  tool_prefix: string
  urlPlaceholder: string
  tags: string[]
  apiKeyHeader?: string
}

export const MCP_CATEGORIES: McpCategoryOption[] = [
  { value: 'general', label: '通用' },
  { value: 'collaboration', label: '协同办公' },
  { value: 'devtools', label: '研发工具' },
  { value: 'data', label: '数据与BI' },
  { value: 'search', label: '联网检索' },
  { value: 'custom', label: '自定义' },
]

export const MCP_AUTH_TYPES: McpAuthOption[] = [
  { value: 'none', label: '无鉴权', hint: '适用于内网受信服务或本地开发端点' },
  { value: 'bearer', label: 'Bearer Token', hint: '自动写入 Authorization: Bearer <token>' },
  { value: 'api_key', label: 'API Key Header', hint: '使用自定义请求头（如 X-API-Key）' },
  { value: 'custom_headers', label: '自定义请求头', hint: '支持配置多组键值请求头' },
]

export const MCP_STARTER_PRESETS: McpStarterPreset[] = [
  {
    key: 'streamable_internal',
    label: '企业内网 HTTP',
    name: 'internal-tools',
    description: '连接企业内网 Streamable HTTP MCP 工具服务',
    category: 'general',
    transport: 'streamable_http',
    auth_type: 'bearer',
    tool_prefix: 'corp',
    urlPlaceholder: 'http://mcp-internal:8080/mcp',
    tags: ['internal'],
  },
  {
    key: 'collab',
    label: '协同办公套件',
    name: 'workspace-collab',
    description: '接入企业文档、日程与审批协同 MCP 服务',
    category: 'collaboration',
    transport: 'streamable_http',
    auth_type: 'bearer',
    tool_prefix: 'collab',
    urlPlaceholder: 'https://mcp.example.com/collab/mcp',
    tags: ['docs', 'workflow'],
  },
  {
    key: 'devtools',
    label: '代码与工单',
    name: 'devtools-hub',
    description: '接入仓库检索、Issue 与 CI/CD 状态 MCP 服务',
    category: 'devtools',
    transport: 'streamable_http',
    auth_type: 'api_key',
    apiKeyHeader: 'X-API-Key',
    tool_prefix: 'dev',
    urlPlaceholder: 'https://mcp.example.com/devtools/mcp',
    tags: ['git', 'ci'],
  },
  {
    key: 'data_bi',
    label: '数据查询 (SSE)',
    name: 'data-gateway',
    description: '通过 SSE 协议连接只读数据查询或 BI 分析工具',
    category: 'data',
    transport: 'sse',
    auth_type: 'api_key',
    apiKeyHeader: 'X-Data-Key',
    tool_prefix: 'bi',
    urlPlaceholder: 'https://mcp.example.com/data/sse',
    tags: ['sql', 'analytics'],
  },
]

export function categoryLabel(value?: string): string {
  return MCP_CATEGORIES.find((c) => c.value === value)?.label ?? '通用'
}

export function authTypeLabel(value?: string): string {
  return MCP_AUTH_TYPES.find((a) => a.value === value)?.label ?? '无鉴权'
}

export function effectiveToolName(toolName: string, toolPrefix?: string): string {
  const prefix = (toolPrefix ?? '').trim()
  return prefix ? `${prefix}__${toolName}` : toolName
}

export function formatMcpAuditAction(action: string): string {
  const map: Record<string, string> = {
    'mcp_server.create': '创建连接器',
    'mcp_server.update': '更新连接器配置',
    'mcp_server.delete': '删除连接器',
    'mcp_server.test': '探测连通性',
    'mcp_server.test_all': '批量健康巡检',
    'mcp_server.tool_invoke': '在线试跑工具',
    'mcp.server.create': '创建连接器',
    'mcp.server.update': '更新连接器配置',
    'mcp.server.delete': '删除连接器',
    'mcp.server.test': '探测连通性',
  }
  return map[action] ?? action
}
