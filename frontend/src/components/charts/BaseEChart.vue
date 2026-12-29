<script setup lang="ts">
import { computed } from 'vue'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { BarChart, LineChart, PieChart, RadarChart } from 'echarts/charts'
import {
  GridComponent,
  LegendComponent,
  RadarComponent,
  TooltipComponent,
} from 'echarts/components'
import type { EChartsCoreOption } from 'echarts/core'
import VChart from 'vue-echarts'
import { useThemeStore } from '@/stores/theme'

use([
  CanvasRenderer,
  LineChart,
  BarChart,
  PieChart,
  RadarChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  RadarComponent,
])

interface Props {
  option: EChartsCoreOption
  height?: string
}

const props = withDefaults(defineProps<Props>(), {
  height: '260px',
})

const emit = defineEmits<{
  'chart-click': [params: unknown]
}>()

const theme = useThemeStore()
const chartTheme = computed(() => (theme.isDark ? 'dark' : undefined))
const themedOption = computed<EChartsCoreOption>(() => ({
  animation: true,
  animationDuration: 450,
  animationEasing: 'cubicOut',
  animationDurationUpdate: 320,
  animationEasingUpdate: 'cubicOut',
  backgroundColor: 'transparent',
  textStyle: {
    fontFamily: "'Inter', 'Noto Sans SC', system-ui, sans-serif",
  },
  ...props.option,
}))

function handleChartClick(params: unknown) {
  emit('chart-click', params)
}
</script>

<template>
  <div class="w-full" :style="{ height: props.height }">
    <VChart
      :option="themedOption"
      :theme="chartTheme"
      autoresize
      class="h-full w-full"
      @click="handleChartClick"
    />
  </div>
</template>
