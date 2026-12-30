<script setup>
// Previstos × realizados por mês (barras lado a lado, um eixo só).
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { corDaSerie, cores, FONTE, tooltipBase } from '../graficos.js'

const props = defineProps({ serie: Array })

const opcao = computed(() => {
  const c = cores()
  return {
    aria: { enabled: true },
    textStyle: { fontFamily: FONTE },
    grid: { left: 4, right: 8, top: 30, bottom: 4, containLabel: true },
    legend: { top: 0, left: 0, icon: 'roundRect', itemWidth: 12, itemHeight: 12, textStyle: { color: c.texto2, fontSize: 12 } },
    tooltip: { ...tooltipBase(c), trigger: 'axis', axisPointer: { type: 'shadow', shadowStyle: { color: c.grade, opacity: 0.4 } } },
    xAxis: { type: 'category', data: props.serie.map((s) => s.rotulo), axisLabel: { color: c.fraco, fontSize: 11 },
      axisLine: { lineStyle: { color: c.eixo } }, axisTick: { show: false } },
    yAxis: { type: 'value', minInterval: 1, splitNumber: 4, axisLabel: { color: c.fraco, fontSize: 11 }, splitLine: { lineStyle: { color: c.grade } } },
    series: [
      { name: 'Previstos', type: 'bar', barMaxWidth: 16, barGap: '15%', itemStyle: { color: corDaSerie('#b9cadb'), borderRadius: [4, 4, 0, 0] },
        data: props.serie.map((s) => s.previstos) },
      { name: 'Realizados', type: 'bar', barMaxWidth: 16, itemStyle: { color: c.serie1, borderRadius: [4, 4, 0, 0] },
        data: props.serie.map((s) => s.realizados) },
    ],
  }
})
</script>

<template>
  <v-chart class="grafico" :option="opcao" autoresize />
</template>

<style scoped>
.grafico { height: 230px; width: 100%; }
</style>
