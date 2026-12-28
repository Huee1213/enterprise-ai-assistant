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
          <SheetTitle class="text-base">API 与流式接入文档</SheetTitle>
        </div>
        <SheetDescription class="text-xs">
          支持 JWT 或 <code>sk-ent-...</code> API 密钥鉴权，兼容 SSE 流式问答与提示词模板调用。
        </SheetDescription>
      </SheetHeader>

      <div class="flex-1 space-y-5 overflow-y-auto px-6 py-5">
        <div class="rounded-xl border border-border bg-surface-subtle p-4">
          <p class="text-xs font-medium text-foreground">当前 API 基础端点</p>
          <p class="mt-1 break-all font-mono text-xs text-muted-foreground">{{ apiBaseUrl }}</p>
        </div>

        <Tabs default-value="curl" class="w-full">
          <TabsList class="grid w-full grid-cols-3 bg-muted">
            <TabsTrigger value="curl" class="text-xs">cURL</TabsTrigger>
            <TabsTrigger value="python" class="text-xs">Python</TabsTrigger>
            <TabsTrigger value="ts" class="text-xs">TypeScript</TabsTrigger>
          </TabsList>

          <TabsContent value="curl" class="mt-3">
            <div class="relative overflow-hidden rounded-xl border border-border bg-surface-subtle">
              <Button
                variant="ghost"
                size="icon-xs"
                class="absolute top-2.5 right-2.5"
                @click="copyCode('curl', curlSnippet)"
              >
                <Transition name="icon-swap" mode="out-in">
                  <Check v-if="copiedTab === 'curl'" key="check" class="size-3.5" />
                  <Copy v-else key="copy" class="size-3.5" />
                </Transition>
              </Button>
              <pre
                class="overflow-x-auto p-4 font-mono text-xs leading-relaxed text-foreground"
              ><code>{{ curlSnippet }}</code></pre>
            </div>
          </TabsContent>

          <TabsContent value="python" class="mt-3">
            <div class="relative overflow-hidden rounded-xl border border-border bg-surface-subtle">
              <Button
                variant="ghost"
                size="icon-xs"
                class="absolute top-2.5 right-2.5"
                @click="copyCode('python', pythonSnippet)"
              >
                <Transition name="icon-swap" mode="out-in">
                  <Check v-if="copiedTab === 'python'" key="check" class="size-3.5" />
                  <Copy v-else key="copy" class="size-3.5" />
                </Transition>
              </Button>
              <pre
                class="overflow-x-auto p-4 font-mono text-xs leading-relaxed text-foreground"
              ><code>{{ pythonSnippet }}</code></pre>
            </div>
          </TabsContent>

          <TabsContent value="ts" class="mt-3">
            <div class="relative overflow-hidden rounded-xl border border-border bg-surface-subtle">
              <Button
                variant="ghost"
                size="icon-xs"
                class="absolute top-2.5 right-2.5"
                @click="copyCode('ts', tsSnippet)"
              >
                <Transition name="icon-swap" mode="out-in">
                  <Check v-if="copiedTab === 'ts'" key="check" class="size-3.5" />
                  <Copy v-else key="copy" class="size-3.5" />
                </Transition>
              </Button>
              <pre
                class="overflow-x-auto p-4 font-mono text-xs leading-relaxed text-foreground"
              ><code>{{ tsSnippet }}</code></pre>
            </div>
          </TabsContent>
        </Tabs>

        <div class="space-y-2.5">
          <p class="text-xs font-medium text-foreground">核心 SSE 事件契约</p>
          <div class="divide-y divide-border rounded-xl border border-border text-xs">
            <div
              class="flex items-center justify-between gap-2 px-3.5 py-2.5 transition-colors duration-150 hover:bg-surface-subtle"
            >
              <code class="font-mono text-foreground">token</code>
              <span class="text-muted-foreground">增量文本流输出</span>
            </div>
            <div
              class="flex items-center justify-between gap-2 px-3.5 py-2.5 transition-colors duration-150 hover:bg-surface-subtle"
            >
              <code class="font-mono text-foreground">sources</code>
              <span class="text-muted-foreground">重排后命中切片与引用得分</span>
            </div>
            <div
              class="flex items-center justify-between gap-2 px-3.5 py-2.5 transition-colors duration-150 hover:bg-surface-subtle"
            >
              <code class="font-mono text-foreground">approval_required</code>
              <span class="text-muted-foreground">敏感工具人工审批挂起事件</span>
            </div>
            <div
              class="flex items-center justify-between gap-2 px-3.5 py-2.5 transition-colors duration-150 hover:bg-surface-subtle"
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
