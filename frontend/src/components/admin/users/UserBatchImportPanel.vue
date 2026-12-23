<script setup lang="ts">
import { computed, ref } from 'vue'
import { useDebounceFn } from '@vueuse/core'
import { toast } from 'vue-sonner'
import { Download, Info, Loader2, Sparkles } from '@lucide/vue'
import { batchImportUsers, checkEmployeeIds } from '@/api/users'
import { parseCsvLine } from '@/utils/csv'
import { generateSecurePassword } from '@/utils/password'
import type { ImportResultItem, ImportRow } from '@/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'

const emit = defineEmits<{
  imported: []
}>()

const IMPORT_HEADER_MAP: Record<string, keyof ImportRow> = {
  工号: 'employee_id',
  employee_id: 'employee_id',
  employeeid: 'employee_id',
  id: 'employee_id',
  用户名: 'username',
  username: 'username',
  账号: 'username',
  login: 'username',
  user: 'username',
  显示名称: 'display_name',
  display_name: 'display_name',
  displayname: 'display_name',
  姓名: 'display_name',
  name: 'display_name',
  密码: 'password',
  password: 'password',
  初始密码: 'password',
  pwd: 'password',
}

const importText = ref('')
const importPassword = ref(generateSecurePassword(12))
const importRows = ref<ImportRow[]>([])
const importDupIds = ref<Set<string>>(new Set())
const employeeIdChecks = ref<Record<string, { registered: boolean }>>({})
const importing = ref(false)
const importError = ref('')
const importResults = ref<ImportResultItem[] | null>(null)

function normalizeHeader(h: string): keyof ImportRow | '' {
  return IMPORT_HEADER_MAP[h.trim().toLowerCase()] || ''
}

function parseImportContent(text: string): ImportRow[] {
  const lines = text
    .replace(/^\uFEFF/, '')
    .replace(/\r\n/g, '\n')
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
  if (!lines.length) return []

  const firstFields = parseCsvLine(lines[0])
  const cols = firstFields.map(normalizeHeader)
  const hasHeader = cols.includes('employee_id') && firstFields.length > 1
  const dataLines = hasHeader ? lines.slice(1) : lines

  return dataLines
    .map((line) => {
      if (hasHeader) {
        const fields = parseCsvLine(line)
        const get = (key: keyof ImportRow) => {
          const i = cols.indexOf(key)
          return i >= 0 ? fields[i] || '' : ''
        }
        return {
          employee_id: get('employee_id'),
          username: get('username'),
          display_name: get('display_name'),
          password: get('password'),
        }
      }
      return { employee_id: line, username: '', display_name: '', password: '' }
    })
    .filter((r) => Boolean(r.employee_id))
}

const debouncedCheckIds = useDebounceFn(async (ids: string[]) => {
  if (!ids.length) return
  try {
    const data = await checkEmployeeIds(ids)
    const next = { ...employeeIdChecks.value }
    for (const item of data) {
      next[item.employee_id] = { registered: item.registered }
    }
    employeeIdChecks.value = next
  } catch {
    // ignore transient check failure
  }
}, 300)

function parseText() {
  importRows.value = parseImportContent(importText.value)
  const ids = importRows.value.map((r) => r.employee_id)
  const seen = new Set<string>()
  const dups = new Set<string>()
  for (const id of ids) {
    if (seen.has(id)) dups.add(id)
    seen.add(id)
  }
  importDupIds.value = dups
  if (ids.length > 0) {
    void debouncedCheckIds(ids)
  }
}

function rowStatus(r: ImportRow): 'invalid' | 'dup' | 'registered' | 'ok' | 'unknown' {
  if (!/^(EMP|ADM)-\d{6}$/.test(r.employee_id)) return 'invalid'
  if (importDupIds.value.has(r.employee_id)) return 'dup'
  const chk = employeeIdChecks.value[r.employee_id]
  if (chk?.registered) return 'registered'
  if (chk !== undefined) return 'ok'
  return 'unknown'
}

const validRowCount = computed(() => importRows.value.filter((r) => rowStatus(r) === 'ok').length)
const registeredCount = computed(
  () => importRows.value.filter((r) => rowStatus(r) === 'registered').length,
)
const errorCount = computed(
  () => importRows.value.filter((r) => rowStatus(r) === 'invalid' || rowStatus(r) === 'dup').length,
)

async function onFileImport(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  importText.value = (await file.text()).trim()
  parseText()
}

function clearRows() {
  importText.value = ''
  importRows.value = []
  importDupIds.value = new Set()
  employeeIdChecks.value = {}
  importResults.value = null
  importError.value = ''
}

function downloadTemplate() {
  const csv =
    '工号,用户名,显示名称,密码\nEMP-000001,zhangsan,张三,Abc12345!x\nEMP-000002,,,\nEMP-000003,,李四,'
  const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = '批量导入用户模板.csv'
  a.click()
  URL.revokeObjectURL(url)
}

async function executeImport() {
  const payload = importRows.value
    .filter((r) => rowStatus(r) === 'ok')
    .map((r) => ({
      employee_id: r.employee_id.trim(),
      username: r.username.trim(),
      display_name: r.display_name.trim(),
      password: r.password,
    }))
  if (!payload.length) return

  importing.value = true
  importResults.value = null
  importError.value = ''
  try {
    const data = await batchImportUsers(payload, importPassword.value)
    importResults.value = data.results
    const created = data.results.filter((r) => r.status === 'created').length
    toast.success(`导入完成：成功创建 ${created} 个账号`)
    emit('imported')
  } catch (err) {
    importError.value = err instanceof Error ? err.message : '导入失败'
  } finally {
    importing.value = false
  }
}

defineExpose({ clearRows })
</script>

<template>
  <div class="space-y-3">
    <div class="rounded-lg border border-primary/20 bg-primary/5 p-3 space-y-1.5">
      <p class="flex items-center gap-1.5 text-xs font-medium">
        <Info class="size-3.5 text-primary" />
        导入文件格式要求（CSV / TXT，UTF-8 编码）
      </p>
      <p class="text-[11px] leading-relaxed text-muted-foreground">
        首行支持中文表头
        <code class="rounded bg-muted px-1 font-mono text-[10px]">工号,用户名,显示名称,密码</code>
        或英文表头
        <code class="rounded bg-muted px-1 font-mono text-[10px]">
          employee_id,username,display_name,password
        </code>
        ，也可每行仅填一个工号。
      </p>
      <Button variant="secondary" size="xs" @click="downloadTemplate">
        <Download class="size-3" />
        下载模板
      </Button>
    </div>

    <div class="flex flex-col gap-1.5 sm:flex-row sm:items-center sm:gap-2">
      <Label class="shrink-0 text-xs text-muted-foreground">初始密码</Label>
      <div class="flex flex-1 gap-1.5">
        <Input
          v-model="importPassword"
          type="text"
          maxlength="128"
          placeholder="留空则自动生成（针对未指定密码的行）"
          class="h-9 flex-1 font-mono text-xs"
        />
        <Button
          variant="outline"
          size="sm"
          class="h-9 shrink-0"
          @click="importPassword = generateSecurePassword(12)"
        >
          <Sparkles class="size-3.5" />
          生成
        </Button>
      </div>
    </div>

    <input
      type="file"
      accept=".txt,.csv"
      class="block w-full text-xs text-muted-foreground file:mr-3 file:rounded-md file:border-0 file:bg-primary file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-primary-foreground hover:file:bg-primary/90"
      @change="onFileImport"
    />

    <Textarea
      v-model="importText"
      rows="4"
      placeholder="工号,用户名,显示名称,密码&#10;EMP-000001,zhangsan,张三,Abc12345!x&#10;EMP-000002,,,"
      class="font-mono text-xs resize-none"
      @input="parseText"
    />

    <div v-if="importRows.length > 0" class="space-y-1.5">
      <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span class="font-medium text-muted-foreground">待预览 {{ importRows.length }} 行</span>
        <span class="text-[11px] text-muted-foreground">
          {{ validRowCount }} 可导入 · {{ registeredCount }} 已注册 · {{ errorCount }} 需处理
        </span>
      </div>
      <div class="max-h-48 overflow-y-auto rounded-lg border border-border">
        <Table>
          <TableHeader class="sticky top-0 bg-muted/40">
            <TableRow class="bg-muted/40 hover:bg-muted/40">
              <TableHead class="text-xs">工号</TableHead>
              <TableHead class="text-xs">用户名</TableHead>
              <TableHead class="text-xs">显示名称</TableHead>
              <TableHead class="text-xs">密码</TableHead>
              <TableHead class="text-xs">状态</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow v-for="(r, i) in importRows" :key="`${i}-${r.employee_id}`">
              <TableCell class="font-mono text-xs">{{ r.employee_id || '—' }}</TableCell>
              <TableCell class="text-xs">{{ r.username || '（默认工号）' }}</TableCell>
              <TableCell class="text-xs">{{ r.display_name || '（默认工号）' }}</TableCell>
              <TableCell class="font-mono text-xs">
                {{ r.password ? '••••••' : '（初始密码）' }}
              </TableCell>
              <TableCell>
                <Badge v-if="rowStatus(r) === 'invalid'" variant="destructive" class="text-[10px]">
                  格式错误
                </Badge>
                <Badge
                  v-else-if="rowStatus(r) === 'dup'"
                  variant="outline"
                  class="border-amber-500/40 bg-amber-500/10 text-[10px] text-amber-600"
                >
                  文件重复
                </Badge>
                <Badge
                  v-else-if="rowStatus(r) === 'registered'"
                  variant="destructive"
                  class="text-[10px]"
                >
                  已注册
                </Badge>
                <Badge
                  v-else-if="rowStatus(r) === 'ok'"
                  variant="outline"
                  class="border-green-500/40 bg-green-500/10 text-[10px] text-green-600"
                >
                  可导入
                </Badge>
                <Badge v-else variant="secondary" class="text-[10px]">检测中...</Badge>
              </TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </div>
    </div>

    <p v-else-if="importText.trim()" class="text-[11px] text-destructive">
      未能解析出有效工号，请检查格式（第一行可加表头「工号,...」）。
    </p>

    <p v-if="importError" class="text-xs text-destructive">{{ importError }}</p>

    <div
      v-if="importResults"
      class="max-h-32 space-y-1 overflow-y-auto rounded-lg border border-border bg-muted/20 p-3"
    >
      <p
        v-for="r in importResults"
        :key="r.employee_id"
        class="text-xs"
        :class="
          r.status === 'created'
            ? 'text-green-600 dark:text-green-400'
            : r.status === 'skipped'
              ? 'text-muted-foreground'
              : 'text-destructive'
        "
      >
        {{ r.employee_id }} — {{ r.status === 'created' ? '已创建' : r.reason || r.status }}
      </p>
    </div>

    <div class="flex justify-end gap-2 pt-2">
      <Button variant="outline" :disabled="importing" @click="clearRows">清空</Button>
      <Button :disabled="importing || validRowCount === 0" @click="executeImport">
        <Loader2 v-if="importing" class="size-4 animate-spin" />
        {{ importing ? '导入中...' : `开始导入${validRowCount > 0 ? ` (${validRowCount})` : ''}` }}
      </Button>
    </div>
  </div>
</template>
