import type { Component } from 'vue'
import {
  BookOpen,
  Bookmark,
  Briefcase,
  Code2,
  Compass,
  Database,
  FlaskConical,
  Folder,
  Layers,
  Rocket,
  Shield,
  Sparkles,
} from '@lucide/vue'
import type { Conversation, FolderColorKey, FolderIconKey } from '@/types'

export interface FolderIconOption {
  key: FolderIconKey
  label: string
  component: Component
}

export interface FolderColorOption {
  key: FolderColorKey
  label: string
  dotClass: string
}

export const FOLDER_ICON_OPTIONS: FolderIconOption[] = [
  { key: 'folder', label: '默认文件夹', component: Folder },
  { key: 'briefcase', label: '项目业务', component: Briefcase },
  { key: 'code', label: '技术研发', component: Code2 },
  { key: 'book-open', label: '资料文档', component: BookOpen },
  { key: 'database', label: '数据知识', component: Database },
  { key: 'sparkles', label: 'AI 专题', component: Sparkles },
  { key: 'shield', label: '合规安全', component: Shield },
  { key: 'layers', label: '产品规划', component: Layers },
  { key: 'bookmark', label: '重点收藏', component: Bookmark },
  { key: 'flask', label: '实验评测', component: FlaskConical },
  { key: 'rocket', label: '发布推进', component: Rocket },
  { key: 'compass', label: '调研探索', component: Compass },
]

export const FOLDER_COLOR_OPTIONS: FolderColorOption[] = [
  { key: 'neutral', label: '中性灰', dotClass: 'bg-foreground/45' },
  { key: 'stone', label: '暖炭石', dotClass: 'bg-stone-500/75 dark:bg-stone-400/75' },
  { key: 'emerald', label: '松石绿', dotClass: 'bg-emerald-500/80' },
  { key: 'sky', label: '雾海蓝', dotClass: 'bg-sky-500/80' },
  { key: 'amber', label: '琥珀黄', dotClass: 'bg-amber-500/80' },
  { key: 'violet', label: '灰藤紫', dotClass: 'bg-violet-500/75' },
  { key: 'rose', label: '蔷薇粉', dotClass: 'bg-rose-500/75' },
]

const ICON_MAP = new Map<FolderIconKey, Component>(
  FOLDER_ICON_OPTIONS.map((item) => [item.key, item.component]),
)

const COLOR_MAP = new Map<FolderColorKey, string>(
  FOLDER_COLOR_OPTIONS.map((item) => [item.key, item.dotClass]),
)

export function resolveFolderIcon(icon?: string | null): Component {
  if (!icon) return Folder
  return ICON_MAP.get(icon as FolderIconKey) ?? Folder
}

export function resolveFolderColorDot(color?: string | null): string {
  if (!color) return 'bg-foreground/45'
  return COLOR_MAP.get(color as FolderColorKey) ?? 'bg-foreground/45'
}

export interface ConversationTimeBucket {
  key: 'pinned' | 'today' | 'week' | 'older'
  label: string
  items: Conversation[]
}

export function groupConversationsByTime(convs: Conversation[]): ConversationTimeBucket[] {
  const pinned: Conversation[] = []
  const today: Conversation[] = []
  const week: Conversation[] = []
  const older: Conversation[] = []

  const now = new Date()
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const sevenDaysAgo = startOfToday - 6 * 24 * 60 * 60 * 1000

  for (const conv of convs) {
    if (conv.is_pinned) {
      pinned.push(conv)
      continue
    }
    const ts = conv.updatedAt instanceof Date ? conv.updatedAt.getTime() : 0
    if (ts >= startOfToday) {
      today.push(conv)
    } else if (ts >= sevenDaysAgo) {
      week.push(conv)
    } else {
      older.push(conv)
    }
  }

  const buckets: ConversationTimeBucket[] = []
  if (pinned.length) buckets.push({ key: 'pinned', label: '置顶', items: pinned })
  if (today.length) buckets.push({ key: 'today', label: '今天', items: today })
  if (week.length) buckets.push({ key: 'week', label: '近 7 天', items: week })
  if (older.length) buckets.push({ key: 'older', label: '更早', items: older })
  return buckets
}
