<script setup>
// Quantidade mês a mês de um módulo (uma série só: sem legenda, o título do cartão nomeia).
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { cores, FONTE, tooltipBase } from '../graficos.js'
import { mesCurto } from '../periodo.js'

const props = defineProps({ meses: Array, valores: Object, indicador: String })

const opcao = computed(() => {
  const c = cores()
  return {
    aria: { enabled: true },
    textStyle: { fontFamily: FONTE },
    grid: { left: 4, right: 8, top: 10, bottom: 4, containLabel: true },
    tooltip: { ...tooltipBase(c), trigger: 'axis', axisPointer: { type: 'shadow', shadowStyle: { color: c.grade, opacity: 0.4 } },
      formatter: (p) => `${mesCurto(props.meses[p[0].dataIndex])}<br/><b>${p[0].value}</b> ${props.indicador.toLowerCase()}` },
    xAxis: {
      type: 'category', data: props.meses.map(mesCurto),
      axisLabel: { color: c.fraco, fontSize: 10, interval: 'auto', hideOverlap: true },
      axisLine: { lineStyle: { color: c.eixo } }, axisTick: { show: false },
    },
    yAxis: {
      type: 'value', minInterval: 1, splitNumber: 3,
      axisLabel: { color: c.fraco, fontSize: 10 }, splitLine: { lineStyle: { color: c.grade } },
    },
    series: [{
      type: 'bar', barMaxWidth: 14, name: props.indicador,
      itemStyle: { color: c.serie1, borderRadius: [4, 4, 0, 0] },
      data: props.meses.map((m) => props.valores?.[m] || 0),
    }],
  }
})
</script>

<template>
  <v-chart class="grafico" :option="opcao" autoresize />
</template>

<style scoped>
.grafico { height: 140px; width: 100%; }
</style>
