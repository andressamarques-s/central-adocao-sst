<script setup>
// Presenças por dia (ou por mês, quando o período é longo). Uma série só; o dia de maior movimento fica em destaque.
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { cores, FONTE, tooltipBase } from '../graficos.js'

const props = defineProps({ serie: { type: Array, default: () => [] }, porMes: Boolean, selecionado: { type: String, default: '' } })
const emit = defineEmits(['escolher'])   // clique numa barra: o item { data, qtd } (o Painel filtra a tela toda por ele)

const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']
const rotulo = (iso) => {
  const [a, m, d] = iso.split('-')
  return props.porMes ? `${MESES[+m - 1]}/${a.slice(2)}` : `${d}/${m}`
}

const opcao = computed(() => {
  const c = cores()
  const maior = Math.max(0, ...props.serie.map((x) => x.qtd))
  return {
    aria: { enabled: true },
    textStyle: { fontFamily: FONTE },
    grid: { left: 4, right: 8, top: 24, bottom: 4, containLabel: true },
    tooltip: { ...tooltipBase(c), trigger: 'axis', axisPointer: { type: 'shadow', shadowStyle: { color: c.grade, opacity: 0.4 } },
      formatter: (p) => `${rotulo(props.serie[p[0].dataIndex].data)}<br/><b>${p[0].value}</b> presenças` },
    xAxis: { type: 'category', data: props.serie.map((x) => rotulo(x.data)),
      axisLabel: { color: c.fraco, fontSize: 10, hideOverlap: true }, axisLine: { lineStyle: { color: c.eixo } }, axisTick: { show: false } },
    yAxis: { type: 'value', minInterval: 1, axisLabel: { color: c.fraco, fontSize: 10 }, splitLine: { lineStyle: { color: c.grade } } },
    series: [{ type: 'bar', barMaxWidth: 42, name: 'Presenças',
      label: { show: props.serie.length <= 31, position: 'top', fontSize: 11, fontWeight: 600, color: c.texto },
      itemStyle: { borderRadius: [6, 6, 0, 0] },
      cursor: 'pointer',
      data: props.serie.map((x) => ({ value: x.qtd, itemStyle: { color: x.qtd === maior && maior > 0 ? c.serie2 || '#f0a12f' : c.serie1,
        opacity: props.selecionado && props.selecionado !== x.data ? 0.3 : 1 } })) }],
  }
})
</script>

<template>
  <v-chart class="grafico" :option="opcao" autoresize @click="(p) => p.dataIndex != null && emit('escolher', serie[p.dataIndex])" />
</template>

<style scoped>
.grafico { height: 240px; width: 100%; }
</style>