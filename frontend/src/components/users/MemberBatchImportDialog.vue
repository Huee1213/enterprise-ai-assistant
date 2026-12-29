<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import { useDebounceFn } from '@vueuse/core'
import { toast } from 'vue-sonner'
import { Download, FileSpreadsheet, Sparkles, Upload } from '@lucide/vue'
import { batchImportUsers, batchImportUsersFile, checkEmployeeIds } from '@/api/users'
import { parseCsvLine } from '@/utils/csv'
import { checkPasswordRules, generateSecurePassword, validatePassword } from '@/utils/password'
import type { ImportResultItem, ImportRow } from '@/types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

interface Props {
  open: boolean
}

const props = defineProps<Props>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  imported: []
}>()

interface PreviewRow extends ImportRow {
  quotaRaw: string
  quotaInvalid: boolean
}

const USERNAME_RE = /^[a-zA-Z0-9_-]{3,50}$/
const EMPLOYEE_ID_RE = /^(EMP|ADM)-\d{6}$/

const HEADER_MAP: Record<string, keyof ImportRow> = {
  工号: 'employee_id',
  employee_id: 'employee_id',
  employeeid: 'employee_id',
  id: 'employee_id',
  账号: 'username',
  用户名: 'username',
  username: 'username',
  login: 'username',
  user: 'username',
  姓名: 'display_name',
  显示名称: 'display_name',
  display_name: 'display_name',
  displayname: 'display_name',
  name: 'display_name',
  部门: 'department',
  所属部门: 'department',
  department: 'department',
  手机号: 'phone',
  电话: 'phone',
  phone: 'phone',
  密码: 'password',
  初始密码: 'password',
  password: 'password',
  pwd: 'password',
  月配额: 'monthly_token_quota',
  '30日配额': 'monthly_token_quota',
  配额: 'monthly_token_quota',
  monthly_token_quota: 'monthly_token_quota',
  quota: 'monthly_token_quota',
}

const mode = ref<'paste' | 'file'>('paste')
const importText = ref('')
const defaultPassword = ref('')
const parsedRows = ref<PreviewRow[]>([])
const dupIds = ref<Set<string>>(new Set())
const dupUsernames = ref<Set<string>>(new Set())
const registeredIds = ref<Record<string, boolean>>({})
const selectedFile = ref<File | null>(null)
const dragOver = ref(false)
const submitting = ref(false)
const resultSummary = ref<{
  total: number
  created: number
  failed: number
  results: ImportResultItem[]
} | null>(null)

const fileInputRef = useTemplateRef<HTMLInputElement>('fileInputRef')
const resultRef = useTemplateRef<HTMLElement>('resultRef')

const defaultPasswordRules = computed(() => checkPasswordRules(defaultPassword.value))
const defaultPasswordError = computed(() =>
  defaultPassword.value ? validatePassword(defaultPassword.value) : '请设置符合策略的默认密码',
)

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      mode.value = 'paste'
      importText.value = ''
      defaultPassword.value = generateSecurePassword(12)
      parsedRows.value = []
      dupIds.value = new Set()
      dupUsernames.value = new Set()
      registeredIds.value = {}
      selectedFile.value = null
      dragOver.value = false
      resultSummary.value = null
    }
  },
)

function parseRowFields(line: string): string[] {
  if (line.includes('\t') && !line.includes(',')) {
    return line.split('\t').map((cell) => cell.trim())
  }
  return parseCsvLine(line)
}

function parseQuotaCell(raw: string): { value: number | null; invalid: boolean } {
  const s = raw.trim().replace(/,/g, '').replace(/\s+/g, '')
  if (!s) return { value: null, invalid: false }
  const upper = s.toUpperCase()
  let mul = 1
  let numStr = upper
  if (upper.endsWith('M')) {
    mul = 1_000_000
    numStr = upper.slice(0, -1)
  } else if (upper.endsWith('K')) {
    mul = 1_000
    numStr = upper.slice(0, -1)
  }
  const n = Number(numStr)
  if (!Number.isFinite(n) || n <= 0) return { value: null, invalid: true }
  const rounded = Math.round(n * mul)
  if (rounded < 1_000 || rounded > 1_000_000_000) return { value: null, invalid: true }
  return { value: rounded, invalid: false }
}

function normalizeHeader(h: string): keyof ImportRow | '' {
  const raw = h.trim()
  return HEADER_MAP[raw] || HEADER_MAP[raw.toLowerCase()] || ''
}

const checkRegisteredDebounced = useDebounceFn(async (ids: string[]) => {
  const unique = Array.from(new Set(ids.filter((id) => Boolean(id))))
  if (!unique.length) {
    registeredIds.value = {}
    return
  }
  try {
    const items = await checkEmployeeIds(unique)
    const map: Record<string, boolean> = {}
    for (const item of items) {
      map[item.employee_id] = item.registered
    }
    registeredIds.value = map
  } catch {
    // ignore check error during preview
  }
}, 350)

function parsePasteText() {
  const lines = importText.value
    .replace(/^\uFEFF/, '')
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .split('\n')
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith('#'))

  if (!lines.length) {
    parsedRows.value = []
    dupIds.value = new Set()
    dupUsernames.value = new Set()
    registeredIds.value = {}
    return
  }

  const firstFields = parseRowFields(lines[0])
  const cols = firstFields.map(normalizeHeader)
  const hasHeader = cols.filter(Boolean).length >= 2
  const dataLines = hasHeader ? lines.slice(1) : lines

  const rows: PreviewRow[] = dataLines.map((line) => {
    const fields = parseRowFields(line)
    if (hasHeader) {
      const getVal = (key: keyof ImportRow) => {
        const idx = cols.indexOf(key)
        return idx >= 0 ? (fields[idx] || '').trim() : ''
      }
      const quotaRaw = getVal('monthly_token_quota')
      const quotaParsed = parseQuotaCell(quotaRaw)
      return {
        employee_id: getVal('employee_id'),
        username: getVal('username'),
        display_name: getVal('display_name'),
        department: getVal('department') || '默认部门',
        phone: getVal('phone'),
        password: getVal('password'),
        monthly_token_quota: quotaParsed.value,
        quotaRaw,
        quotaInvalid: quotaParsed.invalid,
      }
    }
    const quotaRaw = (fields[6] || '').trim()
    const quotaParsed = parseQuotaCell(quotaRaw)
    return {
      employee_id: (fields[0] || '').trim(),
      username: (fields[1] || '').trim(),
      display_name: (fields[2] || '').trim(),
      department: (fields[3] || '').trim() || '默认部门',
      phone: (fields[4] || '').trim(),
      password: (fields[5] || '').trim(),
      monthly_token_quota: quotaParsed.value,
      quotaRaw,
      quotaInvalid: quotaParsed.invalid,
    }
  })

  const seenIds = new Set<string>()
  const dIds = new Set<string>()
  const seenUsers = new Set<string>()
  const dUsers = new Set<string>()
  for (const r of rows) {
    if (r.employee_id) {
      if (seenIds.has(r.employee_id)) dIds.add(r.employee_id)
      seenIds.add(r.employee_id)
    }
    const effectiveUser = r.username || r.employee_id
    if (effectiveUser) {
      if (seenUsers.has(effectiveUser)) dUsers.add(effectiveUser)
      seenUsers.add(effectiveUser)
    }
  }
  parsedRows.value = rows
  dupIds.value = dIds
  dupUsernames.value = dUsers
  resultSummary.value = null
  void checkRegisteredDebounced(rows.map((r) => r.employee_id))
}

watch(importText, () => {
  parsePasteText()
})

function rowStatus(r: PreviewRow): { label: string; cls: string; ok: boolean } {
  const effectiveUser = r.username || r.employee_id
  if (!effectiveUser) {
    return { label: '缺少账号', cls: 'bg-destructive/10 text-destructive', ok: false }
  }
  if (!USERNAME_RE.test(effectiveUser)) {
    return { label: '账号格式无效', cls: 'bg-destructive/10 text-destructive', ok: false }
  }
  if (r.employee_id && !EMPLOYEE_ID_RE.test(r.employee_id)) {
    return { label: '工号格式无效', cls: 'bg-destructive/10 text-destructive', ok: false }
  }
  if (r.quotaInvalid) {
    return { label: '配额无效', cls: 'bg-destructive/10 text-destructive', ok: false }
  }
  if (r.employee_id && dupIds.value.has(r.employee_id)) {
    return {
      label: '工号重复',
      cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
      ok: false,
    }
  }
  if (dupUsernames.value.has(effectiveUser)) {
    return {
      label: '账号重复',
      cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
      ok: false,
    }
  }
  if (r.employee_id && registeredIds.value[r.employee_id]) {
    return {
      label: '已存在',
      cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
      ok: false,
    }
  }
  return {
    label: '待导入',
    cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
    ok: true,
  }
}

const readyCount = computed(() => parsedRows.value.filter((r) => rowStatus(r).ok).length)

function regenerateDefaultPassword() {
  defaultPassword.value = generateSecurePassword(12)
}

function downloadTemplate() {
  const bom = '\uFEFF'
  const content = [
    '工号,账号,姓名,部门,手机号,密码,月配额',
    'EMP-001001,zhangsan,张三,研发中心,13800000001,,2000000',
    'EMP-001002,lisi,李四,产品部,13800000002,,500K',
  ].join('\n')
  const blob = new Blob([bom + content], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'enterprise-members-template.csv'
  link.click()
  URL.revokeObjectURL(url)
}

function triggerFilePick() {
  fileInputRef.value?.click()
}

function handleFileInput(ev: Event) {
  const target = ev.target as HTMLInputElement
  const file = target.files?.[0]
  target.value = ''
  if (file) acceptFile(file)
}

function handleDrop(ev: DragEvent) {
  dragOver.value = false
  const file = ev.dataTransfer?.files?.[0]
  if (file) acceptFile(file)
}

function acceptFile(file: File) {
  const lower = file.name.toLowerCase()
  if (!lower.endsWith('.csv') && !lower.endsWith('.xlsx')) {
    toast.error('仅支持 .csv 或 .xlsx 文件')
    return
  }
  selectedFile.value = file
  resultSummary.value = null
}

function close() {
  emit('update:open', false)
}

const canSubmit = computed(() => {
  if (submitting.value || !defaultPasswordRules.value.allValid) return false
  if (mode.value === 'paste') return parsedRows.value.length > 0
  return Boolean(selectedFile.value)
})

async function handleSubmit() {
  if (!canSubmit.value) return
  submitting.value = true
  try {
    const payloadRows: ImportRow[] = parsedRows.value.map((r) => ({
      employee_id: r.employee_id,
      username: r.username,
      display_name: r.display_name,
      department: r.department,
      phone: r.phone,
      password: r.password,
      monthly_token_quota: r.monthly_token_quota,
    }))
    const res =
      mode.value === 'paste'
        ? await batchImportUsers(payloadRows, defaultPassword.value.trim())
        : await batchImportUsersFile(selectedFile.value!, defaultPassword.value.trim())
    resultSummary.value = res
    await nextTick()
    resultRef.value?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    if (res.created > 0) {
      toast.success(`成功导入 ${res.created} 名成员${res.failed ? `，失败 ${res.failed} 条` : ''}`)
      emit('imported')
    } else {
      toast.error(`未能导入任何成员（失败 ${res.failed} 条）`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量导入失败')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Dialog :open="props.open" @update:open="emit('update:open', $event)">
    <DialogContent class="flex max-h-[88vh] flex-col gap-0 overflow-hidden p-0 sm:max-w-2xl">
      <DialogHeader class="border-b border-border px-6 py-4">
        <DialogTitle class="text-sm font-semibold">批量导入成员</DialogTitle>
        <DialogDescription class="text-xs">
          支持 CSV / Excel 制表符文本粘贴实时查重预览，或直接上传 .csv / .xlsx 表格文件。
        </DialogDescription>
      </DialogHeader>

      <div class="flex-1 space-y-4 overflow-y-auto px-6 py-4">
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div class="min-w-0 flex-1 space-y-1.5">
            <Label for="batch-import-default-pwd" class="text-[11.5px] text-muted-foreground"
              >默认初始密码（行内密码留空时使用）</Label
            >
            <div class="flex gap-1.5">
              <Input
                id="batch-import-default-pwd"
                v-model="defaultPassword"
                name="defaultPassword"
                class="h-8 font-mono text-xs"
                placeholder="含大小写、数字与特殊字符"
              />
              <Button
                type="button"
                variant="outline"
                size="xs"
                class="h-8 shrink-0 rounded-full px-3"
                @click="regenerateDefaultPassword"
              >
                <Sparkles class="size-3" />
                重新生成
              </Button>
            </div>
            <p v-if="!defaultPasswordRules.allValid" class="text-[11px] text-destructive">
              {{ defaultPasswordError }}
            </p>
          </div>
          <Button
            type="button"
            variant="outline"
            size="xs"
            class="mt-6 h-8 shrink-0 rounded-full px-3"
            @click="downloadTemplate"
          >
            <Download class="size-3" />
            下载 CSV 模板
          </Button>
        </div>

        <Tabs v-model="mode">
          <TabsList class="h-9">
            <TabsTrigger value="paste" class="text-xs">文本粘贴预览</TabsTrigger>
            <TabsTrigger value="file" class="text-xs">文件上传（CSV / XLSX）</TabsTrigger>
          </TabsList>

          <TabsContent value="paste" class="mt-3 space-y-3">
            <Textarea
              id="batch-import-text"
              v-model="importText"
              name="importText"
              aria-label="批量导入成员文本"
              rows="5"
              class="font-mono text-xs leading-5"
              placeholder="支持逗号 CSV 或直接从 Excel 复制粘贴（Tab 分隔）：&#10;工号,账号,姓名,部门,手机号,密码,月配额&#10;EMP-001001,zhangsan,张三,研发中心,13800000001,,2M"
            />
            <div v-if="parsedRows.length" class="space-y-2">
              <div class="flex items-center justify-between text-[11.5px] text-muted-foreground">
                <span>共解析 {{ parsedRows.length }} 条记录</span>
                <span class="tabular-nums">预计就绪 {{ readyCount }} 条</span>
              </div>
              <div class="max-h-48 overflow-auto rounded-xl border border-border">
                <table class="w-full text-left text-[11.5px]">
                  <thead class="border-b border-border bg-surface-subtle text-muted-foreground">
                    <tr>
                      <th class="px-3 py-2">工号</th>
                      <th class="px-3 py-2">账号 / 姓名</th>
                      <th class="px-3 py-2">部门</th>
                      <th class="px-3 py-2">配额</th>
                      <th class="px-3 py-2 text-right">校验</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-border/70">
                    <tr v-for="(r, idx) in parsedRows" :key="`${r.employee_id}-${idx}`">
                      <td class="px-3 py-1.5 font-mono text-[11px]">
                        {{ r.employee_id || '自动' }}
                      </td>
                      <td class="px-3 py-1.5">
                        <span class="font-mono">{{ r.username || '—' }}</span>
                        <span v-if="r.display_name" class="ml-1.5 text-muted-foreground">
                          {{ r.display_name }}
                        </span>
                      </td>
                      <td class="px-3 py-1.5 text-muted-foreground">
                        {{ r.department || '默认部门' }}
                      </td>
                      <td class="px-3 py-1.5 font-mono text-muted-foreground tabular-nums">
                        <span v-if="r.quotaInvalid" class="text-destructive">{{ r.quotaRaw }}</span>
                        <span v-else>{{
                          r.monthly_token_quota
                            ? r.monthly_token_quota.toLocaleString('zh-CN')
                            : '继承'
                        }}</span>
                      </td>
                      <td class="px-3 py-1.5 text-right">
                        <span
                          class="rounded-full px-2 py-0.5 text-[10px] font-medium"
                          :class="rowStatus(r).cls"
                        >
                          {{ rowStatus(r).label }}
                        </span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </TabsContent>

          <TabsContent value="file" class="mt-3">
            <input
              ref="fileInputRef"
              type="file"
              accept=".csv,.xlsx"
              class="hidden"
              @change="handleFileInput"
            />
            <div
              class="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border border-dashed px-6 py-10 text-center transition-colors"
              :class="
                dragOver
                  ? 'border-primary bg-primary/5'
                  : 'border-border bg-surface-subtle hover:bg-accent/50'
              "
              @click="triggerFilePick"
              @dragover.prevent="dragOver = true"
              @dragleave.prevent="dragOver = false"
              @drop.prevent="handleDrop"
            >
              <FileSpreadsheet v-if="selectedFile" class="size-7 text-foreground" />
              <Upload v-else class="size-7 text-muted-foreground" />
              <p v-if="selectedFile" class="text-xs font-medium text-foreground">
                {{ selectedFile.name }}
              </p>
              <p v-else class="text-xs font-medium text-foreground">
                点击选择或拖拽 .csv / .xlsx 文件至此
              </p>
              <p class="text-[11px] text-muted-foreground">
                支持中英文表头：工号、账号、姓名、部门、手机号、密码、月配额（如 2M / 500K）
              </p>
            </div>
          </TabsContent>
        </Tabs>

        <div
          v-if="resultSummary"
          ref="resultRef"
          class="space-y-2 rounded-xl border border-border bg-surface-subtle p-3"
        >
          <div class="flex flex-wrap items-center gap-3 text-xs">
            <span class="font-medium text-foreground">导入结果</span>
            <span class="text-muted-foreground tabular-nums">总计 {{ resultSummary.total }}</span>
            <span class="text-emerald-700 tabular-nums dark:text-emerald-400">
              成功 {{ resultSummary.created }}
            </span>
            <span v-if="resultSummary.failed > 0" class="text-destructive tabular-nums">
              失败 {{ resultSummary.failed }}
            </span>
          </div>
          <div v-if="resultSummary.results.length" class="max-h-36 space-y-1 overflow-y-auto">
            <div
              v-for="(item, idx) in resultSummary.results"
              :key="`${item.employee_id}-${item.username}-${idx}`"
              class="flex items-center justify-between gap-2 text-[11px]"
            >
              <span class="font-mono text-foreground">
                {{ item.employee_id || '—' }} / {{ item.username || '—' }}
              </span>
              <span
                :class="
                  item.status === 'created'
                    ? 'text-emerald-700 dark:text-emerald-400'
                    : 'text-destructive'
                "
              >
                {{ item.status === 'created' ? '成功' : item.reason || '失败' }}
              </span>
            </div>
          </div>
        </div>
      </div>

      <DialogFooter class="border-t border-border px-6 py-3.5">
        <Button type="button" variant="outline" size="sm" class="rounded-full" @click="close">
          关闭
        </Button>
        <Button
          type="button"
          size="sm"
          class="rounded-full px-5"
          :disabled="!canSubmit"
          @click="handleSubmit"
        >
          {{ submitting ? '导入中...' : '开始导入' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
