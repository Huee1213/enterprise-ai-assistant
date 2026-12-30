import type { Component } from 'vue'
import {
  BookOpen,
  Bot,
  Briefcase,
  Code2,
  Compass,
  Cpu,
  Database,
  Globe,
  Scale,
  Shield,
  Sparkles,
  Wrench,
} from '@lucide/vue'
import type { AgentColorKey, AgentIconKey, AgentVisibility } from '@/types'

export interface AgentIconOption {
  key: AgentIconKey
  label: string
  component: Component
}

export interface AgentColorOption {
  key: AgentColorKey
  label: string
  dotClass: string
}

export const AGENT_ICON_OPTIONS: AgentIconOption[] = [
  { key: 'bot', label: '智能体', component: Bot },
  { key: 'sparkles', label: '全能助手', component: Sparkles },
  { key: 'book-open', label: '文档写作', component: BookOpen },
  { key: 'code', label: '研发编码', component: Code2 },
  { key: 'shield', label: '合规审查', component: Shield },
  { key: 'database', label: '数据分析', component: Database },
  { key: 'briefcase', label: '业务流程', component: Briefcase },
  { key: 'cpu', label: '模型引擎', component: Cpu },
  { key: 'globe', label: '联网调研', component: Globe },
  { key: 'scale', label: '法务风控', component: Scale },
  { key: 'wrench', label: '运维排障', component: Wrench },
  { key: 'compass', label: '探索导航', component: Compass },
]

export const AGENT_COLOR_OPTIONS: AgentColorOption[] = [
  { key: 'neutral', label: '中性灰', dotClass: 'bg-foreground/45' },
  { key: 'stone', label: '暖炭石', dotClass: 'bg-stone-500/75 dark:bg-stone-400/75' },
  { key: 'emerald', label: '松石绿', dotClass: 'bg-emerald-500/80' },
  { key: 'sky', label: '雾海蓝', dotClass: 'bg-sky-500/80' },
  { key: 'amber', label: '琥珀黄', dotClass: 'bg-amber-500/80' },
  { key: 'violet', label: '灰藤紫', dotClass: 'bg-violet-500/75' },
  { key: 'rose', label: '蔷薇粉', dotClass: 'bg-rose-500/75' },
]

const ICON_MAP = new Map<AgentIconKey, Component>(
  AGENT_ICON_OPTIONS.map((item) => [item.key, item.component]),
)

const COLOR_MAP = new Map<AgentColorKey, string>(
  AGENT_COLOR_OPTIONS.map((item) => [item.key, item.dotClass]),
)

export function resolveAgentIcon(icon?: string | null): Component {
  if (!icon) return Bot
  return ICON_MAP.get(icon as AgentIconKey) ?? Bot
}

export function resolveAgentColorDot(color?: string | null): string {
  if (!color) return 'bg-foreground/45'
  return COLOR_MAP.get(color as AgentColorKey) ?? 'bg-foreground/45'
}

export const AGENT_STATUS_META: Record<string, { label: string; badgeClass: string }> = {
  active: {
    label: '已发布',
    badgeClass: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
  },
  draft: {
    label: '草稿',
    badgeClass: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
  },
  disabled: {
    label: '已停用',
    badgeClass: 'bg-muted text-muted-foreground',
  },
}

export function resolveAgentStatusMeta(status?: string | null) {
  return (
    AGENT_STATUS_META[status || 'active'] ?? {
      label: status || '未知',
      badgeClass: 'bg-muted text-muted-foreground',
    }
  )
}

export const AGENT_VISIBILITY_OPTIONS: {
  key: AgentVisibility
  label: string
  description: string
}[] = [
  { key: 'public', label: '全员公开', description: '工作空间内所有成员均可选择使用。' },
  { key: 'department', label: '指定部门', description: '仅所选部门成员及创建者/管理员可见。' },
  { key: 'private', label: '仅创建者', description: '仅创建者本人及超级管理员可见。' },
]

export function normalizeAgentVisibility(raw?: string | null): AgentVisibility {
  const val = (raw || '').trim()
  const lower = val.toLowerCase()
  if (!val || lower === 'public' || val.includes('全员') || val === '公开') return 'public'
  if (lower === 'department' || val.includes('部门')) return 'department'
  if (lower === 'private' || val.includes('仅创建者') || val.includes('私有')) return 'private'
  return 'public'
}

export function resolveAgentVisibilityLabel(raw?: string | null): string {
  const key = normalizeAgentVisibility(raw)
  return AGENT_VISIBILITY_OPTIONS.find((o) => o.key === key)?.label ?? '全员公开'
}

export const LEGACY_TOOL_ALIASES: Record<string, string> = {
  kb_hybrid_search: 'knowledge_search',
  searxng_web_search: 'web_search',
}

export function normalizeToolIds(list?: string[] | null): string[] {
  if (!Array.isArray(list)) return []
  const seen = new Set<string>()
  const out: string[] = []
  for (const raw of list) {
    const clean = (raw || '').trim()
    if (!clean) continue
    const canonical = LEGACY_TOOL_ALIASES[clean] ?? clean
    if (!seen.has(canonical)) {
      seen.add(canonical)
      out.push(canonical)
    }
  }
  return out
}

export const DEFAULT_BUILTIN_TOOLS = [
  {
    id: 'knowledge_search',
    name: '企业知识库混合检索',
    description: '在当前用户有权限的知识库中执行 pgvector 向量 + BM25 全文 + 重排检索。',
    config_key: 'enable_knowledge_search',
    globally_enabled: true,
  },
  {
    id: 'web_search',
    name: 'SearXNG 联网元搜索',
    description: '通过企业自托管 SearXNG 搜索引擎检索实时网页信息。',
    config_key: 'enable_web_search',
    globally_enabled: true,
  },
  {
    id: 'summarize_text',
    name: '长文本结构化摘要',
    description: '调用当前模型对较长文本生成简洁、准确的简体中文结构化摘要。',
    config_key: 'enable_summarize',
    globally_enabled: true,
  },
  {
    id: 'get_current_time',
    name: '获取当前时间与时区',
    description: '返回服务器当前日期、时间与时区信息，辅助时效性问答。',
    config_key: 'enable_time_tool',
    globally_enabled: true,
  },
]
