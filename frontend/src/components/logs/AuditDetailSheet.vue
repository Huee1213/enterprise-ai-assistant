<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { Check, Copy, Filter, ShieldAlert } from '@lucide/vue'
import { useAuditLogDetailQuery } from '@/queries/audit'
import { formatDateTime } from '@/utils/format'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

interface Props {
  open: boolean
  logId: number | null
}

const props = defineProps<Props>()

const emit = defineEmits<{
  'update:open': [val: boolean]
  filterByRequestId: [requestId: string]
  openTrace: [traceId: string]
}>()

const copied = ref(false)

const detailQuery = useAuditLogDetailQuery(
  computed(() => props.logId),
  computed(() => props.open),
)

const detail = computed(() => detailQuery.data.value ?? null)
const log = computed(() => detail.value?.log ?? null)

const prettyDetail = computed(() => {
  if (!log.value) return '{}'
  return JSON.stringify(log.value.detail || {}, null, 2)
})

function riskBadge(risk: string | undefined) {
  if (risk === 'high') return { label: '高危', cls: 'bg-destructive/10 text-destructive' }
  if (risk === 'medium') {
    return { label: '中风险', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  }
  return { label: '低风险', cls: 'bg-surface-pill text-muted-foreground' }
}

function handleOpenChange(val: boolean) {
  emit('update:open', val)
}

function handleFilterReqId() {
  if (!log.value?.request_id) return
  emit('filterByRequestId', log.value.request_id)
  emit('update:open', false)
}

function handleJumpTrace(traceId: string) {
  emit('update:open', false)
  emit('openTrace', traceId)
}

async function copyJson() {
  try {
    await navigator.clipboard.writeText(prettyDetail.value)
    copied.value = true
    toast.success('已复制审计详情 JSON')
    window.setTimeout(() => {
      copied.value = false
    }, 1500)
  } catch {
    toast.info('请手动选中复制')
  }
}
</script>

<template>
  <Sheet :open="open" @update:open="handleOpenChange">
    <SheetContent side="right" class="flex w-[92vw] flex-col gap-0 p-0 sm:max-w-xl">
      <SheetHeader class="border-b border-border px-6 py-4">
        <div class="flex flex-wrap items-center gap-2 pr-6">
          <ShieldAlert class="size-4 text-muted-foreground" />
          <SheetTitle class="text-base">
            {{ log?.action_label || log?.action || '审计日志详情' }}
          </SheetTitle>
          <span
            v-if="log"
            class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
            :class="riskBadge(log.risk).cls"
          >
            {{ riskBadge(log.risk).label }}
          </span>
        </div>
        <SheetDescription v-if="log" class="mt-1 font-mono text-xs">
          #{{ log.id }} · {{ log.action }} · {{ formatDateTime(log.created_at) }}
        </SheetDescription>
      </SheetHeader>

      <div class="flex-1 space-y-5 overflow-y-auto px-6 py-5">
        <div
          v-if="detailQuery.isLoading.value && !detail"
          class="py-12 text-center text-xs text-muted-foreground"
        >
          正在加载审计详情...
        </div>

        <template v-else-if="detail && log">
          <dl class="grid grid-cols-2 gap-3 rounded-xl border border-border p-4 text-xs">
            <div>
              <dt class="text-muted-foreground">操作成员</dt>
              <dd class="mt-0.5 font-medium text-foreground">{{ log.username || 'system' }}</dd>
            </div>
            <div>
              <dt class="text-muted-foreground">业务分类</dt>
              <dd class="mt-0.5 font-medium text-foreground">
                {{ log.category_label || log.category || '—' }}
              </dd>
            </div>
            <div>
              <dt class="text-muted-foreground">资源类型 / ID</dt>
              <dd class="mt-0.5 break-all font-mono">
                {{ log.resource_type || '—' }}
                <span v-if="log.resource_id"> · {{ log.resource_id }}</span>
              </dd>
            </div>
            <div>
              <dt class="text-muted-foreground">来源 IP</dt>
              <dd class="mt-0.5 font-mono">{{ log.ip_address || '—' }}</dd>
            </div>
            <div class="col-span-2">
              <dt class="text-muted-foreground">Request ID</dt>
              <dd class="mt-1 flex flex-wrap items-center gap-2">
                <code class="break-all font-mono text-foreground">{{ log.request_id || '—' }}</code>
                <Button
                  v-if="log.request_id"
                  variant="outline"
                  size="xs"
                  class="rounded-full"
                  @click="handleFilterReqId"
                >
                  <Filter class="size-3" />
                  按此请求筛选
                </Button>
              </dd>
            </div>
          </dl>

          <div class="space-y-2">
            <div class="flex items-center justify-between">
              <p class="text-xs font-semibold text-foreground">完整变更载荷（detail）</p>
              <Button variant="ghost" size="xs" @click="copyJson">
                <Check v-if="copied" class="size-3 text-emerald-600" />
                <Copy v-else class="size-3" />
                复制 JSON
              </Button>
            </div>
            <pre
              class="max-h-72 overflow-auto rounded-xl border border-border bg-surface-subtle p-4 font-mono text-[11.5px] leading-relaxed"
            ><code>{{ prettyDetail }}</code></pre>
          </div>

          <div v-if="detail.correlated_traces.length" class="space-y-2">
            <p class="text-xs font-semibold text-foreground">同请求关联 LLM 追踪</p>
            <div class="divide-y divide-border rounded-xl border border-border text-xs">
              <button
                v-for="tr in detail.correlated_traces"
                :key="tr.id"
                type="button"
                class="flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-left transition-colors hover:bg-surface-subtle"
                @click="handleJumpTrace(tr.id)"
              >
                <div class="min-w-0">
                  <p class="truncate font-medium">{{ tr.query_preview || tr.mode }}</p>
                  <p class="font-mono text-[10.5px] text-muted-foreground">
                    {{ tr.id }} · {{ tr.model }}
                  </p>
                </div>
                <span class="shrink-0 font-mono text-[11px] text-muted-foreground tabular-nums">
                  {{ tr.total_tokens }} tok
                </span>
              </button>
            </div>
          </div>

          <div v-if="detail.correlated_audits.length" class="space-y-2">
            <p class="text-xs font-semibold text-foreground">同请求其他审计事件</p>
            <div class="divide-y divide-border rounded-xl border border-border text-xs">
              <div
                v-for="other in detail.correlated_audits"
                :key="other.id"
                class="flex items-center justify-between gap-2 px-3.5 py-2"
              >
                <div>
                  <span class="font-medium">{{ other.action_label || other.action }}</span>
                  <span class="ml-1.5 font-mono text-[10.5px] text-muted-foreground">
                    {{ other.action }}
                  </span>
                </div>
                <span class="font-mono text-[10.5px] text-muted-foreground">
                  {{ formatDateTime(other.created_at) }}
                </span>
              </div>
            </div>
          </div>
        </template>
      </div>
    </SheetContent>
  </Sheet>
</template>
