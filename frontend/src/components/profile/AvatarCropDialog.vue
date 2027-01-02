<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import { toast } from 'vue-sonner'
import { ImagePlus, Link2, Loader2, RotateCcw, Trash2, Upload, ZoomIn, ZoomOut } from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { avatarUrlInputValue, isExternalImageUrl, isUploadedAvatar } from '@/utils/avatar'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const props = withDefaults(
  defineProps<{
    open: boolean
    maxAvatarSizeMb?: number
  }>(),
  {
    maxAvatarSizeMb: 5,
  },
)

const emit = defineEmits<{
  'update:open': [value: boolean]
  updated: []
}>()

const auth = useAuthStore()
const activeTab = ref<'upload' | 'url'>('upload')
const fileInput = useTemplateRef<HTMLInputElement>('fileInput')
const canvasRef = useTemplateRef<HTMLCanvasElement>('canvasRef')

const isDraggingFile = ref(false)
const uploading = ref(false)
const savingUrl = ref(false)
const removing = ref(false)
const errorMsg = ref('')

const urlInput = ref('')

// Crop state
const rawFile = ref<File | null>(null)
const loadedImg = ref<HTMLImageElement | null>(null)
const previewDataUrl = ref('')
const zoom = ref(1)
const offsetX = ref(0)
const offsetY = ref(0)
const isPanning = ref(false)
let panStartX = 0
let panStartY = 0
let panOriginX = 0
let panOriginY = 0

const CANVAS_SIZE = 256

const isOpen = computed({
  get: () => props.open,
  set: (v: boolean) => emit('update:open', v),
})

const currentAvatarUrl = computed(() => auth.user?.avatar_url || '')
const userInitial = computed(() => {
  const n = auth.user?.display_name || auth.user?.username || 'A'
  return n.trim().slice(0, 1).toUpperCase()
})
const hasSelectedImage = computed(() => Boolean(loadedImg.value))

function resetCropState() {
  rawFile.value = null
  loadedImg.value = null
  previewDataUrl.value = ''
  zoom.value = 1
  offsetX.value = 0
  offsetY.value = 0
  errorMsg.value = ''
}

function drawCropCanvas() {
  const canvas = canvasRef.value
  const img = loadedImg.value
  if (!canvas || !img) return
  let ctx: CanvasRenderingContext2D | null = null
  try {
    ctx = canvas.getContext('2d')
  } catch {
    return
  }
  if (!ctx) return

  ctx.clearRect(0, 0, CANVAS_SIZE, CANVAS_SIZE)
  const iw = img.naturalWidth || img.width || 1
  const ih = img.naturalHeight || img.height || 1
  const coverScale = Math.max(CANVAS_SIZE / iw, CANVAS_SIZE / ih)
  const scale = coverScale * zoom.value
  const drawW = iw * scale
  const drawH = ih * scale

  const maxOffsetX = Math.max(0, (drawW - CANVAS_SIZE) / 2)
  const maxOffsetY = Math.max(0, (drawH - CANVAS_SIZE) / 2)
  offsetX.value = Math.max(-maxOffsetX, Math.min(maxOffsetX, offsetX.value))
  offsetY.value = Math.max(-maxOffsetY, Math.min(maxOffsetY, offsetY.value))

  const dx = (CANVAS_SIZE - drawW) / 2 + offsetX.value
  const dy = (CANVAS_SIZE - drawH) / 2 + offsetY.value

  ctx.fillStyle = '#171716'
  ctx.fillRect(0, 0, CANVAS_SIZE, CANVAS_SIZE)
  ctx.drawImage(img, dx, dy, drawW, drawH)
}

watch([zoom, offsetX, offsetY], () => {
  drawCropCanvas()
})

watch(
  () => props.open,
  (opened) => {
    if (opened) {
      activeTab.value = 'upload'
      resetCropState()
      urlInput.value = avatarUrlInputValue(currentAvatarUrl.value)
    }
  },
)

function handleTabChange(val: string | number) {
  const s = String(val)
  if (s === 'upload' || s === 'url') {
    activeTab.value = s
    errorMsg.value = ''
  }
}

function triggerFileSelect() {
  fileInput.value?.click()
}

function processFile(file: File) {
  errorMsg.value = ''
  if (!file.type.startsWith('image/')) {
    errorMsg.value = '请选择 PNG、JPG、GIF 或 WebP 格式的图片文件'
    return
  }
  const maxBytes = props.maxAvatarSizeMb * 1024 * 1024
  if (file.size > maxBytes) {
    errorMsg.value = `图片大小不能超过 ${props.maxAvatarSizeMb}MB`
    return
  }
  rawFile.value = file
  const reader = new FileReader()
  reader.onload = () => {
    const dataUrl = typeof reader.result === 'string' ? reader.result : ''
    if (!dataUrl) {
      errorMsg.value = '读取图片失败，请重试'
      return
    }
    previewDataUrl.value = dataUrl
    const img = new Image()
    img.onload = async () => {
      loadedImg.value = img
      zoom.value = 1
      offsetX.value = 0
      offsetY.value = 0
      await nextTick()
      drawCropCanvas()
    }
    img.onerror = () => {
      errorMsg.value = '无法解析该图片文件，请更换其他图片'
      resetCropState()
    }
    img.src = dataUrl
  }
  reader.onerror = () => {
    errorMsg.value = '读取图片失败，请重试'
  }
  reader.readAsDataURL(file)
}

function handleFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) processFile(file)
}

function handleDragOver(event: DragEvent) {
  event.preventDefault()
  isDraggingFile.value = true
}

function handleDragLeave() {
  isDraggingFile.value = false
}

function handleDrop(event: DragEvent) {
  event.preventDefault()
  isDraggingFile.value = false
  const file = event.dataTransfer?.files?.[0]
  if (file) processFile(file)
}

function startPan(event: PointerEvent) {
  if (!loadedImg.value) return
  isPanning.value = true
  panStartX = event.clientX
  panStartY = event.clientY
  panOriginX = offsetX.value
  panOriginY = offsetY.value
  ;(event.currentTarget as HTMLElement | null)?.setPointerCapture?.(event.pointerId)
}

function movePan(event: PointerEvent) {
  if (!isPanning.value) return
  offsetX.value = panOriginX + (event.clientX - panStartX)
  offsetY.value = panOriginY + (event.clientY - panStartY)
}

function endPan() {
  isPanning.value = false
}

function resetPosition() {
  zoom.value = 1
  offsetX.value = 0
  offsetY.value = 0
}

function handleZoomInput(event: Event) {
  const val = Number((event.target as HTMLInputElement).value)
  if (Number.isFinite(val)) {
    zoom.value = Math.max(1, Math.min(3, val))
  }
}

function zoomOutStep() {
  zoom.value = Math.max(1, Number((zoom.value - 0.15).toFixed(2)))
}

function zoomInStep() {
  zoom.value = Math.min(3, Number((zoom.value + 0.15).toFixed(2)))
}

async function canvasToFile(): Promise<File | null> {
  const canvas = canvasRef.value
  if (!canvas || !loadedImg.value || typeof canvas.toBlob !== 'function') {
    return rawFile.value
  }
  return new Promise((resolve) => {
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          resolve(rawFile.value)
          return
        }
        resolve(new File([blob], 'avatar.png', { type: 'image/png' }))
      },
      'image/png',
      0.92,
    )
  })
}

async function uploadCroppedAvatar() {
  if (!rawFile.value || uploading.value) return
  errorMsg.value = ''
  uploading.value = true
  try {
    const fileToUpload = (await canvasToFile()) || rawFile.value
    await auth.uploadAvatar(fileToUpload)
    toast.success('头像已裁剪并更新')
    emit('updated')
    isOpen.value = false
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '头像上传失败'
  } finally {
    uploading.value = false
  }
}

async function applyExternalUrl() {
  const url = urlInput.value.trim()
  if (!url) return
  if (!isExternalImageUrl(url)) {
    errorMsg.value = '请输入以 http:// 或 https:// 开头的图片链接'
    return
  }
  errorMsg.value = ''
  savingUrl.value = true
  try {
    await auth.updateSelfProfile({ avatar_url: url })
    toast.success('在线头像已更新')
    emit('updated')
    isOpen.value = false
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '更新头像失败'
  } finally {
    savingUrl.value = false
  }
}

async function handleRemoveAvatar() {
  if (!currentAvatarUrl.value || removing.value) return
  errorMsg.value = ''
  removing.value = true
  try {
    await auth.deleteAvatar()
    urlInput.value = ''
    resetCropState()
    toast.success('头像已移除')
    emit('updated')
    isOpen.value = false
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '移除头像失败'
  } finally {
    removing.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="isOpen">
    <DialogContent class="max-w-md rounded-2xl">
      <DialogHeader>
        <DialogTitle class="text-base font-semibold">更换头像</DialogTitle>
        <DialogDescription class="text-xs">
          支持本地图片正方形裁剪上传（上限 {{ maxAvatarSizeMb }}MB）或使用在线图片链接。
        </DialogDescription>
      </DialogHeader>

      <Tabs :model-value="activeTab" class="w-full" @update:model-value="handleTabChange">
        <TabsList class="grid w-full grid-cols-2 rounded-full bg-surface-subtle p-0.5">
          <TabsTrigger value="upload" class="rounded-full text-xs">
            <ImagePlus class="mr-1.5 size-3.5" />
            上传与裁剪
          </TabsTrigger>
          <TabsTrigger value="url" class="rounded-full text-xs">
            <Link2 class="mr-1.5 size-3.5" />
            在线链接
          </TabsTrigger>
        </TabsList>

        <TabsContent value="upload" class="mt-4 space-y-4">
          <input
            ref="fileInput"
            type="file"
            accept="image/png,image/jpeg,image/gif,image/webp"
            class="hidden"
            @change="handleFileChange"
          />

          <div v-if="!hasSelectedImage">
            <button
              type="button"
              class="flex w-full flex-col items-center justify-center gap-2.5 rounded-2xl border border-dashed px-4 py-8 text-center transition-colors duration-150"
              :class="
                isDraggingFile
                  ? 'border-foreground bg-surface-subtle'
                  : 'border-border bg-surface-subtle/50 hover:border-foreground/40 hover:bg-surface-subtle'
              "
              @click="triggerFileSelect"
              @dragover="handleDragOver"
              @dragleave="handleDragLeave"
              @drop="handleDrop"
            >
              <Avatar class="size-16 border border-border">
                <AvatarImage
                  v-if="currentAvatarUrl"
                  :src="currentAvatarUrl"
                  :alt="auth.user?.display_name || auth.user?.username"
                />
                <AvatarFallback class="bg-surface-pill text-lg font-semibold">
                  {{ userInitial }}
                </AvatarFallback>
              </Avatar>
              <div class="space-y-1">
                <p class="flex items-center justify-center gap-1.5 text-xs font-medium">
                  <Upload class="size-3.5" />
                  点击选择或拖拽图片至此处
                </p>
                <p class="text-[11px] text-muted-foreground">
                  PNG / JPG / GIF / WebP · 不超过 {{ maxAvatarSizeMb }}MB
                </p>
              </div>
            </button>
          </div>

          <div v-else class="space-y-3">
            <div class="flex flex-col items-center gap-2">
              <div
                class="relative size-64 cursor-grab overflow-hidden rounded-full border-2 border-border bg-surface-canvas select-none active:cursor-grabbing"
                style="touch-action: none"
                @pointerdown="startPan"
                @pointermove="movePan"
                @pointerup="endPan"
                @pointercancel="endPan"
              >
                <canvas
                  ref="canvasRef"
                  :width="CANVAS_SIZE"
                  :height="CANVAS_SIZE"
                  class="size-full"
                />
              </div>
              <p class="text-[11px] text-muted-foreground">拖拽调整位置，缩放后将按圆形头像展示</p>
            </div>

            <div
              class="flex items-center gap-2 rounded-xl border border-border bg-surface-subtle px-3 py-2"
            >
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                aria-label="缩小"
                @click="zoomOutStep"
              >
                <ZoomOut class="size-3.5" />
              </Button>
              <input
                type="range"
                min="1"
                max="3"
                step="0.05"
                :value="zoom"
                class="h-1.5 flex-1 cursor-pointer accent-foreground"
                aria-label="头像缩放比例"
                @input="handleZoomInput"
              />
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                aria-label="放大"
                @click="zoomInStep"
              >
                <ZoomIn class="size-3.5" />
              </Button>
              <span
                class="w-10 text-right font-mono text-[11px] text-muted-foreground tabular-nums"
              >
                {{ Math.round(zoom * 100) }}%
              </span>
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                title="重置位置"
                aria-label="重置裁剪位置"
                @click="resetPosition"
              >
                <RotateCcw class="size-3.5" />
              </Button>
            </div>

            <div class="flex items-center justify-between gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                class="rounded-full text-xs"
                @click="triggerFileSelect"
              >
                重选图片
              </Button>
              <Button
                type="button"
                size="sm"
                class="rounded-full px-5 text-xs"
                :disabled="uploading"
                @click="uploadCroppedAvatar"
              >
                <Loader2 v-if="uploading" class="size-3.5 animate-spin" />
                {{ uploading ? '上传中...' : '保存裁剪头像' }}
              </Button>
            </div>
          </div>
        </TabsContent>

        <TabsContent value="url" class="mt-4 space-y-4">
          <div
            class="flex items-center gap-3.5 rounded-xl border border-border bg-surface-subtle p-3"
          >
            <Avatar class="size-12 border border-border">
              <AvatarImage
                v-if="urlInput.trim() && isExternalImageUrl(urlInput)"
                :src="urlInput.trim()"
                alt="头像预览"
              />
              <AvatarImage
                v-else-if="currentAvatarUrl"
                :src="currentAvatarUrl"
                :alt="auth.user?.display_name || auth.user?.username"
              />
              <AvatarFallback class="bg-surface-pill text-sm font-semibold">
                {{ userInitial }}
              </AvatarFallback>
            </Avatar>
            <div class="min-w-0 flex-1 text-xs">
              <p class="font-medium">在线头像预览</p>
              <p class="mt-0.5 text-[11px] text-muted-foreground">
                {{
                  isUploadedAvatar(currentAvatarUrl)
                    ? '当前使用本地上传头像，输入新链接将自动替换并清理旧文件。'
                    : '仅支持 http:// 或 https:// 开头的公网图片地址。'
                }}
              </p>
            </div>
          </div>

          <div class="space-y-1.5">
            <Label class="text-xs">图片链接</Label>
            <Input
              v-model="urlInput"
              placeholder="https://example.com/avatar.png"
              class="text-xs"
              @keydown.enter="applyExternalUrl"
            />
          </div>

          <Button
            type="button"
            class="w-full rounded-full text-xs"
            :disabled="savingUrl || !urlInput.trim()"
            @click="applyExternalUrl"
          >
            <Loader2 v-if="savingUrl" class="size-3.5 animate-spin" />
            {{ savingUrl ? '应用中...' : '应用在线头像' }}
          </Button>
        </TabsContent>
      </Tabs>

      <p v-if="errorMsg" class="rounded-xl bg-destructive/10 px-3 py-2 text-xs text-destructive">
        {{ errorMsg }}
      </p>

      <div
        v-if="currentAvatarUrl"
        class="flex items-center justify-between border-t border-border/60 pt-3"
      >
        <span class="text-[11px] text-muted-foreground">不需要自定义头像？</span>
        <Button
          type="button"
          variant="ghost"
          size="xs"
          class="rounded-full text-xs text-destructive hover:bg-destructive/10 hover:text-destructive"
          :disabled="removing || uploading || savingUrl"
          @click="handleRemoveAvatar"
        >
          <Loader2 v-if="removing" class="size-3.5 animate-spin" />
          <Trash2 v-else class="size-3.5" />
          移除当前头像
        </Button>
      </div>
    </DialogContent>
  </Dialog>
</template>
