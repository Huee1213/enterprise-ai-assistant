<script setup lang="ts">
import { onMounted, onUnmounted, useTemplateRef, watch } from 'vue'
import { EditorState } from '@codemirror/state'
import {
  Decoration,
  EditorView,
  MatchDecorator,
  ViewPlugin,
  keymap,
  placeholder as cmPlaceholder,
} from '@codemirror/view'
import type { DecorationSet, ViewUpdate } from '@codemirror/view'
import { defaultKeymap, history, historyKeymap } from '@codemirror/commands'
import { markdown } from '@codemirror/lang-markdown'
import { autocompletion } from '@codemirror/autocomplete'
import type { CompletionContext } from '@codemirror/autocomplete'

interface Props {
  modelValue: string
  variables?: string[]
  placeholder?: string
  readonly?: boolean
  minHeight?: string
}

const props = withDefaults(defineProps<Props>(), {
  variables: () => [],
  placeholder: '输入系统提示词，使用 {{variable}} 声明动态变量...',
  readonly: false,
  minHeight: '280px',
})

const emit = defineEmits<{
  'update:modelValue': [value: string]
  variablesDetected: [names: string[]]
}>()

const containerRef = useTemplateRef<HTMLDivElement>('containerRef')
let view: EditorView | null = null

const variableMatcher = new MatchDecorator({
  regexp: /\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}/g,
  decoration: Decoration.mark({ class: 'cm-var-pill' }),
})

const variablePlugin = ViewPlugin.fromClass(
  class {
    decorations: DecorationSet
    constructor(editorView: EditorView) {
      this.decorations = variableMatcher.createDeco(editorView)
    }
    update(update: ViewUpdate) {
      this.decorations = variableMatcher.updateDeco(update, this.decorations)
    }
  },
  {
    decorations: (v) => v.decorations,
  },
)

function extractVariables(text: string): string[] {
  const names = new Set<string>()
  const re = /\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}/g
  let m: RegExpExecArray | null = re.exec(text)
  while (m) {
    if (m[1]) names.add(m[1])
    m = re.exec(text)
  }
  return Array.from(names)
}

function variableCompletion(context: CompletionContext) {
  const word = context.matchBefore(/\{\{\s*\w*/)
  if (!word) return null
  if (word.from === word.to && !context.explicit) return null
  return {
    from: word.from,
    options: props.variables.map((name) => ({
      label: `{{${name}}}`,
      type: 'variable',
      apply: `{{${name}}}`,
      detail: '变量',
    })),
  }
}

function insertText(snippet: string) {
  if (!view || props.readonly) return
  const sel = view.state.selection.main
  view.dispatch({
    changes: { from: sel.from, to: sel.to, insert: snippet },
    selection: { anchor: sel.from + snippet.length },
  })
  view.focus()
}

defineExpose({ insertText })

onMounted(() => {
  if (!containerRef.value) return
  const state = EditorState.create({
    doc: props.modelValue,
    extensions: [
      history(),
      keymap.of([...defaultKeymap, ...historyKeymap]),
      markdown(),
      EditorView.lineWrapping,
      cmPlaceholder(props.placeholder),
      variablePlugin,
      autocompletion({ override: [variableCompletion] }),
      EditorView.editable.of(!props.readonly),
      EditorView.updateListener.of((update) => {
        if (update.docChanged) {
          const nextDoc = update.state.doc.toString()
          emit('update:modelValue', nextDoc)
          emit('variablesDetected', extractVariables(nextDoc))
        }
      }),
    ],
  })
  view = new EditorView({ state, parent: containerRef.value })
})

watch(
  () => props.modelValue,
  (nextVal) => {
    if (!view) return
    const current = view.state.doc.toString()
    if (nextVal !== current) {
      view.dispatch({
        changes: { from: 0, to: current.length, insert: nextVal },
      })
    }
  },
)

onUnmounted(() => {
  view?.destroy()
  view = null
})
</script>

<template>
  <div ref="containerRef" class="cm-prompt-editor w-full" :style="{ minHeight }" />
</template>
