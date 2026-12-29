<script setup lang="ts">
import { computed, ref } from 'vue'
import { Check, Copy, Terminal } from '@lucide/vue'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const open = defineModel<boolean>('open', { default: false })
const copiedTab = ref<string | null>(null)

const apiBaseUrl = computed(() => {
  if (typeof window !== 'undefined' && window.location?.origin) {
    return `${window.location.origin}/api/v1`
  }
  return '/api/v1'
})

const openaiBaseUrl = computed(() => `${apiBaseUrl.value}/openai`)

const openaiPythonSnippet = computed(
  () => `from openai import OpenAI

client = OpenAI(
    base_url="${openaiBaseUrl.value}",
    api_key="sk-ent-YOUR_KEY",
)

# 1. 获取可用模型与企业智能体 (agent:<id>)
models = client.models.list()
print([m.id for m in models.data])

# 2. 流式对话（支持指定智能体或传递 extra_body={"kb_ids": [...]}）
stream = client.chat.completions.create(
    model="",
    messages=[{"role": "user", "content": "总结企业差旅报销标准"}],
    stream=True,
    extra_body={"mode": "rag", "kb_ids": [], "include_sources": True},
)
for chunk in stream:
    delta = chunk.choices[0].delta.content if chunk.choices else None
    if delta:
        print(delta, end="", flush=True)`,
)

const openaiTsSnippet = computed(
  () => `import OpenAI from 'openai'

const client = new OpenAI({
  baseURL: '${openaiBaseUrl.value}',
  apiKey: 'sk-ent-YOUR_KEY',
})

const resp = await client.chat.completions.create({
  model: '', // 也可传入 'agent:<agent_id>'
  messages: [{ role: 'user', content: '查询差旅住宿上限' }],
})
console.log(resp.choices[0]?.message?.content)`,
)

const curlSnippet = computed(
  () => `curl -N -X POST ${apiBaseUrl.value}/chat/stream \\
  -H "Authorization: Bearer sk-ent-YOUR_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{
    "message": "总结企业差旅报销标准",
    "mode": "agent",
    "kb_ids": []
  }'`,
)

const pythonSnippet = computed(
  () => `import httpx

headers = {"Authorization": "Bearer sk-ent-YOUR_KEY"}
payload = {
    "message": "请评审首页输入体验",
    "variable_values": {
        "product_type": "企业知识助手",
        "goal_of_screen": "提升首问完成率"
    },
    "kb_ids": []
}

with httpx.stream(
    "POST",
    "${apiBaseUrl.value}/prompts/{prompt_id}/playground/stream",
    json=payload,
    headers=headers,
) as r:
    for line in r.iter_lines():
        if line.startswith("data:"):
            print(line)`,
)

const tsSnippet = computed(
  () => `const res = await fetch('/api/v1/chat/stream', {
  method: 'POST',
  headers: {
    Authorization: 'Bearer sk-ent-YOUR_KEY',
    'Content-Type': 'application/json',
  },
  body: JSON.stringify({
    message: '查询知识库中差旅住宿上限',
    mode: 'rag',
    kb_ids: [],
  }),
})`,
)

const scopeGuide = [
  { scope: 'chat:stream', desc: '原生问答与 OpenAI 兼容对话补全（含附件与标题辅助）' },
  { scope: 'chat:read / write', desc: '读写会话、历史消息、文件夹与协作画布' },
  { scope: 'knowledge:read / write', desc: '只读检索与文档元数据 / 上传与管理知识库' },
  { scope: 'prompts:read / run / write', desc: '浏览模板 / 运行调试流 / 编辑与发布提示词' },
  { scope: 'agents:read', desc: '获取智能体目录与 /openai/models 模型列表' },
  { scope: 'evals:read / write', desc: '查看或执行评测任务与异步批处理任务' },
  { scope: 'audit:read', desc: '只读查询用量报表、调用链追踪与审计日志' },
]

const errorCodes = [
  { code: '401 API_KEY_REVOKED / DISABLED / EXPIRED', desc: '密钥已吊销、已暂停或超过有效期' },
  { code: '403 API_KEY_ROUTE_FORBIDDEN', desc: '高危管理面路由（用户/密钥/配置/MCP）已硬隔离' },
  { code: '403 API_KEY_SCOPE_DENIED', desc: '缺少当前接口所需的业务 Scope' },
  { code: '403 API_KEY_IP_DENIED / MODEL_DENIED', desc: '来源 IP 或调用模型不在白名单内' },
  {
    code: '429 API_KEY_RATE_LIMITED',
    desc: '触发分钟 RPM 限流（附 Retry-After 与 X-RateLimit-*）',
  },
  { code: '429 API_KEY_QUOTA_EXCEEDED', desc: '已达单 Key 30 日 Token 配额上限' },
]

async function copyCode(key: string, text: string) {
  try {
    await navigator.clipboard.writeText(text)
    copiedTab.value = key
    toast.success('已复制示例代码')
    window.setTimeout(() => {
      if (copiedTab.value === key) copiedTab.value = null
    }, 1500)
  } catch {
    toast.error('复制失败，请手动选中')
  }
}
</script>

<template>
  <Sheet v-model:open="open">
    <SheetContent side="right" class="flex w-[92vw] flex-col gap-0 p-0 sm:max-w-xl">
      <SheetHeader class="border-b border-border px-6 py-4">
        <div class="flex items-center gap-2">
          <Terminal class="size-4 text-muted-foreground" />
          <SheetTitle class="text-base">API 与 OpenAI 兼容接入文档</SheetTitle>
        </div>
        <SheetDescription class="text-xs">
          支持 JWT 或 <code>sk-ent-...</code> API 密钥鉴权，提供原生 SSE 与标准 OpenAI 兼容网关。
        </SheetDescription>
      </SheetHeader>

      <div class="flex-1 space-y-5 overflow-y-auto px-6 py-5">
        <div class="grid gap-2.5 sm:grid-cols-2">
          <div class="rounded-xl border border-border bg-surface-subtle p-3.5">
            <p class="text-[11px] font-medium text-muted-foreground">原生 API 基础端点</p>
            <p class="mt-1 break-all font-mono text-[11.5px] text-foreground">{{ apiBaseUrl }}</p>
          </div>
          <div class="rounded-xl border border-border bg-surface-subtle p-3.5">
            <p class="text-[11px] font-medium text-muted-foreground">OpenAI 兼容 Base URL</p>
            <p class="mt-1 break-all font-mono text-[11.5px] text-foreground">
              {{ openaiBaseUrl }}
            </p>
          </div>
        </div>

        <Tabs default-value="openai-py" class="w-full">
          <TabsList class="grid w-full grid-cols-5 bg-muted">
            <TabsTrigger value="openai-py" class="text-[11px]">OpenAI Py</TabsTrigger>
            <TabsTrigger value="openai-ts" class="text-[11px]">OpenAI TS</TabsTrigger>
            <TabsTrigger value="curl" class="text-[11px]">cURL</TabsTrigger>
            <TabsTrigger value="python" class="text-[11px]">Prompt</TabsTrigger>
            <TabsTrigger value="ts" class="text-[11px]">Fetch</TabsTrigger>
          </TabsList>

          <TabsContent value="openai-py" class="mt-3">
            <div class="relative overflow-hidden rounded-xl border border-border bg-surface-subtle">
              <Button
                variant="ghost"
                size="icon-xs"
                class="absolute top-2.5 right-2.5"
                aria-label="复制 OpenAI Python 示例"
                @click="copyCode('openai-py', openaiPythonSnippet)"
              >
                <Transition name="icon-swap" mode="out-in">
                  <Check v-if="copiedTab === 'openai-py'" key="check" class="size-3.5" />
                  <Copy v-else key="copy" class="size-3.5" />
                </Transition>
              </Button>
              <pre
                class="overflow-x-auto p-4 font-mono text-[11.5px] leading-relaxed text-foreground"
              ><code>{{ openaiPythonSnippet }}</code></pre>
            </div>
          </TabsContent>

          <TabsContent value="openai-ts" class="mt-3">
            <div class="relative overflow-hidden rounded-xl border border-border bg-surface-subtle">
              <Button
                variant="ghost"
                size="icon-xs"
                class="absolute top-2.5 right-2.5"
                aria-label="复制 OpenAI TypeScript 示例"
                @click="copyCode('openai-ts', openaiTsSnippet)"
              >
                <Transition name="icon-swap" mode="out-in">
                  <Check v-if="copiedTab === 'openai-ts'" key="check" class="size-3.5" />
                  <Copy v-else key="copy" class="size-3.5" />
                </Transition>
              </Button>
              <pre
                class="overflow-x-auto p-4 font-mono text-[11.5px] leading-relaxed text-foreground"
              ><code>{{ openaiTsSnippet }}</code></pre>
            </div>
          </TabsContent>

          <TabsContent value="curl" class="mt-3">
            <div class="relative overflow-hidden rounded-xl border border-border bg-surface-subtle">
              <Button
                variant="ghost"
                size="icon-xs"
                class="absolute top-2.5 right-2.5"
                aria-label="复制 cURL 示例"
                @click="copyCode('curl', curlSnippet)"
              >
                <Transition name="icon-swap" mode="out-in">
                  <Check v-if="copiedTab === 'curl'" key="check" class="size-3.5" />
                  <Copy v-else key="copy" class="size-3.5" />
                </Transition>
              </Button>
              <pre
                class="overflow-x-auto p-4 font-mono text-[11.5px] leading-relaxed text-foreground"
              ><code>{{ curlSnippet }}</code></pre>
            </div>
          </TabsContent>

          <TabsContent value="python" class="mt-3">
            <div class="relative overflow-hidden rounded-xl border border-border bg-surface-subtle">
              <Button
                variant="ghost"
                size="icon-xs"
                class="absolute top-2.5 right-2.5"
                aria-label="复制 Python Prompt 示例"
                @click="copyCode('python', pythonSnippet)"
              >
                <Transition name="icon-swap" mode="out-in">
                  <Check v-if="copiedTab === 'python'" key="check" class="size-3.5" />
                  <Copy v-else key="copy" class="size-3.5" />
                </Transition>
              </Button>
              <pre
                class="overflow-x-auto p-4 font-mono text-[11.5px] leading-relaxed text-foreground"
              ><code>{{ pythonSnippet }}</code></pre>
            </div>
          </TabsContent>

          <TabsContent value="ts" class="mt-3">
            <div class="relative overflow-hidden rounded-xl border border-border bg-surface-subtle">
              <Button
                variant="ghost"
                size="icon-xs"
                class="absolute top-2.5 right-2.5"
                aria-label="复制 Fetch 示例"
                @click="copyCode('ts', tsSnippet)"
              >
                <Transition name="icon-swap" mode="out-in">
                  <Check v-if="copiedTab === 'ts'" key="check" class="size-3.5" />
                  <Copy v-else key="copy" class="size-3.5" />
                </Transition>
              </Button>
              <pre
                class="overflow-x-auto p-4 font-mono text-[11.5px] leading-relaxed text-foreground"
              ><code>{{ tsSnippet }}</code></pre>
            </div>
          </TabsContent>
        </Tabs>

        <div class="space-y-2">
          <p class="text-xs font-medium text-foreground">标准 Scope 权限矩阵</p>
          <div class="divide-y divide-border rounded-xl border border-border text-xs">
            <div
              v-for="row in scopeGuide"
              :key="row.scope"
              class="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 transition-colors hover:bg-surface-subtle"
            >
              <code class="font-mono text-[11px] text-foreground">{{ row.scope }}</code>
              <span class="text-[11.5px] text-muted-foreground">{{ row.desc }}</span>
            </div>
          </div>
        </div>

        <div class="space-y-2">
          <p class="text-xs font-medium text-foreground">限流响应头与安全错误码</p>
          <div
            class="rounded-xl border border-border bg-surface-subtle px-3.5 py-2.5 font-mono text-[11px] text-muted-foreground"
          >
            X-RateLimit-Limit · X-RateLimit-Remaining · X-RateLimit-Reset · Retry-After
          </div>
          <div class="divide-y divide-border rounded-xl border border-border text-xs">
            <div
              v-for="err in errorCodes"
              :key="err.code"
              class="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 transition-colors hover:bg-surface-subtle"
            >
              <code class="font-mono text-[10.5px] text-foreground">{{ err.code }}</code>
              <span class="text-[11.5px] text-muted-foreground">{{ err.desc }}</span>
            </div>
          </div>
        </div>

        <div class="space-y-2">
          <p class="text-xs font-medium text-foreground">核心 SSE 事件契约</p>
          <div class="divide-y divide-border rounded-xl border border-border text-xs">
            <div
              class="flex items-center justify-between gap-2 px-3.5 py-2 transition-colors hover:bg-surface-subtle"
            >
              <code class="font-mono text-foreground">token</code>
              <span class="text-muted-foreground">增量文本流输出</span>
            </div>
            <div
              class="flex items-center justify-between gap-2 px-3.5 py-2 transition-colors hover:bg-surface-subtle"
            >
              <code class="font-mono text-foreground">sources</code>
              <span class="text-muted-foreground">重排后命中切片与引用得分</span>
            </div>
            <div
              class="flex items-center justify-between gap-2 px-3.5 py-2 transition-colors hover:bg-surface-subtle"
            >
              <code class="font-mono text-foreground">approval_required</code>
              <span class="text-muted-foreground">敏感工具人工审批挂起事件</span>
            </div>
            <div
              class="flex items-center justify-between gap-2 px-3.5 py-2 transition-colors hover:bg-surface-subtle"
            >
              <code class="font-mono text-foreground">usage</code>
              <span class="text-muted-foreground">Token 消耗、TTFT 与总耗时</span>
            </div>
          </div>
        </div>
      </div>
    </SheetContent>
  </Sheet>
</template>
