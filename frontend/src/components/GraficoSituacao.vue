<script setup>
// Quantas empresas estão em cada situação, por módulo (barras empilhadas horizontais).
// Clicar num segmento filtra a tabela por aquele módulo + situação.
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { cores, FONTE, tooltipBase } from '../graficos.js'
import { SITUACOES, token } from '../situacao.js'

const props = defineProps({ modulos: Array, empresas: Array })
const emit = defineEmits(['selecionar'])
const ORDEM = ['ATIVO', 'ATENCAO', 'OCIOSO', 'SEM MOVIMENTO']

const considerados = computed(() => props.modulos.filter((m) => !m.pendente))

const opcao = computed(() => {
  const c = cores()
  const mods = [...considerados.value].reverse() // ECharts desenha de baixo para cima
  return {
    aria: { enabled: true },
    textStyle: { fontFamily: FONTE },
    grid: { left: 8, right: 24, top: 36, bottom: 8, containLabel: true },
    legend: {
      top: 0, left: 0, icon: 'roundRect', itemWidth: 12, itemHeight: 12,
      textStyle: { color: c.texto2, fontSize: 12 },
      data: ORDEM.map((s) => SITUACOES[s].rotulo),
    },
    tooltip: { ...tooltipBase(c), trigger: 'axis', axisPointer: { type: 'shadow', shadowStyle: { color: c.grade, opacity: 0.4 } } },
    xAxis: {
      type: 'value', minInterval: 1,
      axisLabel: { color: c.fraco, fontSize: 11 }, splitLine: { lineStyle: { color: c.grade } },
    },
    yAxis: {
      type: 'category', data: mods.map((m) => m.titulo),
      axisLabel: { color: c.texto2, fontSize: 12 }, axisLine: { lineStyle: { color: c.eixo } }, axisTick: { show: false },
    },
    series: ORDEM.map((s) => ({
      name: SITUACOES[s].rotulo,
      type: 'bar', stack: 'total', barWidth: 14, situacao: s,
      itemStyle: { color: token(SITUACOES[s].cor), borderColor: c.superficie, borderWidth: 1, borderRadius: 3 },
      emphasis: { focus: 'series' },
      data: mods.map((m) => props.empresas.filter((e) => e.modulos[m.chave].situacao === s).length),
    })),
  }
})

function clicar(evento) {
  const mods = [...considerados.value].reverse()
  emit('selecionar', { modulo: mods[evento.dataIndex].chave, situacao: ORDEM[evento.seriesIndex] })
}
</script>

<template>
  <v-chart class="grafico" :option="opcao" autoresize @click="clicar" />
</template>

<style scoped>
.grafico { height: 460px; width: 100%; cursor: pointer; }
</style>
