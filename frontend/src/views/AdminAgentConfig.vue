<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Loader2, RotateCcw, Undo2 } from '@lucide/vue'
import { SECTION_LABEL, type SectionKey, useAgentConfig } from '@/composables/useAgentConfig'
import { useTabDirection } from '@/composables/useTabDirection'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import LlmConfigSection from '@/components/admin/agent/LlmConfigSection.vue'
import EmbeddingConfigSection from '@/components/admin/agent/EmbeddingConfigSection.vue'
import RetrievalConfigSection from '@/components/admin/agent/RetrievalConfigSection.vue'
import AgentBehaviorSection from '@/components/admin/agent/AgentBehaviorSection.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

const cfg = useAgentConfig()
const confirmResetAll = ref(false)
const sections: SectionKey[] = ['llm', 'embed', 'retrieval', 'agent']
const tabTransition = useTabDirection(cfg.activeTab, sections)

onMounted(() => {
  void cfg.loadConfig()
})

function handleConfirmResetAll() {
  confirmResetAll.value = false
  void cfg.resetAll()
}
</script>

<template>
  <div class="mx-auto max-w-5xl px-4 py-5 md:px-8 md:py-6 space-y-5">
    <div class="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
      <div>
        <h1 class="text-xl font-bold tracking-tight">智能体配置</h1>
        <p class="mt-0.5 text-sm text-muted-foreground">按分区独立配置、独立保存，保存后即时生效</p>
      </div>
      <div class="flex items-center gap-2">
        <Button
          variant="outline"
          size="sm"
          :disabled="!cfg.anyUnsaved.value || cfg.embeddingBusy.value"
          @click="cfg.discardAll()"
        >
          <Undo2 class="size-3.5" />
          撤销修改
        </Button>
        <Button
          variant="outline"
          size="sm"
          :disabled="cfg.resetting.value || !cfg.canReset.value || cfg.embeddingBusy.value"
          @click="confirmResetAll = true"
        >
          <Loader2 v-if="cfg.resetting.value" class="size-3.5 animate-spin" />
          <RotateCcw v-else class="size-3.5" />
          {{ cfg.resetting.value ? '重置中...' : '恢复全局默认' }}
        </Button>
      </div>
    </div>

    <Transition name="panel-fade" mode="out-in">
      <div v-if="cfg.loading.value" key="loading" class="space-y-4">
        <Skeleton class="h-10 w-80 max-w-full rounded-xl" />
        <Card class="gap-0 overflow-hidden py-0 shadow-xs">
          <div class="border-b border-border/60 bg-muted/30 px-6 py-4 space-y-2">
            <Skeleton class="h-4 w-28" />
            <Skeleton class="h-3 w-56" />
          </div>
          <CardContent class="space-y-4 px-6 py-5">
            <Skeleton v-for="i in 5" :key="i" class="h-9 w-full" />
          </CardContent>
        </Card>
      </div>

      <Tabs v-else key="content" v-model="cfg.activeTab.value" class="space-y-4">
        <div class="max-w-full overflow-x-auto">
          <TabsList class="justify-start">
            <TabsTrigger v-for="s in sections" :key="s" :value="s" class="gap-1.5">
              <span>{{ SECTION_LABEL[s] }}</span>
              <Badge
                v-if="cfg.sectionDiffCount(s) > 0"
                variant="outline"
                class="border-amber-500/40 bg-amber-500/10 px-1.5 py-0 text-[10px] text-amber-600 dark:text-amber-400"
              >
                {{ cfg.sectionDiffCount(s) }}
              </Badge>
            </TabsTrigger>
          </TabsList>
        </div>

        <div class="overflow-x-clip">
          <Transition :name="tabTransition" mode="out-in">
            <div :key="cfg.activeTab.value" role="tabpanel">
              <LlmConfigSection
                v-if="cfg.activeTab.value === 'llm'"
                :config="cfg.config.value"
                :llm-provider="cfg.llmProvider.value"
                :llm-api-key="cfg.llmApiKey.value"
                :llm-api-base="cfg.llmApiBase.value"
                :fetched-models="cfg.fetchedModels.value"
                :fetching-models="cfg.fetchingModels.value"
                :saving="cfg.saving.value"
                :resetting-section="cfg.resettingSection.value"
                :diff-count="cfg.sectionDiffCount('llm')"
                :can-save="cfg.sectionCanSave('llm')"
                :can-discard="cfg.sectionCanDiscard('llm')"
                :can-reset="cfg.sectionCanReset('llm')"
                :is-modified="cfg.isModified"
                @update:llm-provider="cfg.onProviderChange($event)"
                @update:llm-api-key="cfg.llmApiKey.value = $event"
                @update:llm-api-base="cfg.llmApiBase.value = $event"
                @update:model="cfg.config.value.llm_model = $event"
                @update:temperature="cfg.config.value.llm_temperature = $event"
                @update:max-tokens="cfg.config.value.llm_max_tokens = $event"
                @fetch-models="cfg.fetchModels()"
                @save="cfg.saveSection('llm')"
                @discard="cfg.discardSection('llm')"
                @reset="cfg.resetSection('llm')"
              />

              <EmbeddingConfigSection
                v-else-if="cfg.activeTab.value === 'embed'"
                :config="cfg.config.value"
                :emb-provider="cfg.embProvider.value"
                :emb-api-key="cfg.embApiKey.value"
                :emb-api-base="cfg.embApiBase.value"
                :emb-fetched-models="cfg.embFetchedModels.value"
                :emb-fetching-models="cfg.embFetchingModels.value"
                :emb-local-models="cfg.embLocalModels.value"
                :emb-fetching-local="cfg.embFetchingLocal.value"
                :deleting-model="cfg.deletingModel.value"
                :selected-local-cached="cfg.selectedLocalCached.value"
                :embedding-busy="cfg.embeddingBusy.value"
                :embedding-progress="cfg.embeddingProgress.value"
                :embedding-stage-text="cfg.embeddingStageText.value"
                :saving="cfg.saving.value"
                :resetting-section="cfg.resettingSection.value"
                :diff-count="cfg.sectionDiffCount('embed')"
                :can-save="cfg.sectionCanSave('embed')"
                :can-discard="cfg.sectionCanDiscard('embed')"
                :can-reset="cfg.sectionCanReset('embed')"
                :is-modified="cfg.isModified"
                @update:emb-provider="cfg.onEmbProviderChange($event)"
                @update:emb-api-key="cfg.embApiKey.value = $event"
                @update:emb-api-base="cfg.embApiBase.value = $event"
                @update:embedding-model="cfg.config.value.embedding_model = $event"
                @update:download-provider="cfg.config.value.embedding_download_provider = $event"
                @fetch-emb-models="cfg.fetchEmbModels()"
                @fetch-local-models="cfg.fetchLocalModels()"
                @delete-local-model="cfg.deleteLocalModel($event)"
                @save="cfg.saveSection('embed')"
                @discard="cfg.discardSection('embed')"
                @reset="cfg.resetSection('embed')"
              />

              <RetrievalConfigSection
                v-else-if="cfg.activeTab.value === 'retrieval'"
                :config="cfg.config.value"
                :saving="cfg.saving.value"
                :resetting-section="cfg.resettingSection.value"
                :diff-count="cfg.sectionDiffCount('retrieval')"
                :can-save="cfg.sectionCanSave('retrieval')"
                :can-discard="cfg.sectionCanDiscard('retrieval')"
                :can-reset="cfg.sectionCanReset('retrieval')"
                :is-modified="cfg.isModified"
                @update-field="(k, v) => (cfg.config.value[k] = v)"
                @save="cfg.saveSection('retrieval')"
                @discard="cfg.discardSection('retrieval')"
                @reset="cfg.resetSection('retrieval')"
              />

              <AgentBehaviorSection
                v-else
                :config="cfg.config.value"
                :saving="cfg.saving.value"
                :resetting-section="cfg.resettingSection.value"
                :diff-count="cfg.sectionDiffCount('agent')"
                :can-save="cfg.sectionCanSave('agent')"
                :can-discard="cfg.sectionCanDiscard('agent')"
                :can-reset="cfg.sectionCanReset('agent')"
                :is-modified="cfg.isModified"
                @update-field="(k, v) => (cfg.config.value[k] = v)"
                @save="cfg.saveSection('agent')"
                @discard="cfg.discardSection('agent')"
                @reset="cfg.resetSection('agent')"
              />
            </div>
          </Transition>
        </div>
      </Tabs>
    </Transition>

    <ConfirmDialog
      v-if="confirmResetAll"
      title="恢复全局默认配置"
      message="确定清空所有数据库配置覆盖，并将全部参数恢复为环境变量默认值？此操作不可撤销。"
      destructive
      :loading="cfg.resetting.value"
      @confirm="handleConfirmResetAll"
      @cancel="confirmResetAll = false"
    />
  </div>
</template>
