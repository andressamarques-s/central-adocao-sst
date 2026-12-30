<script setup>
// Pizza (rosca) genérica: fatias = [{ nome, valor, cor }]; o total e o rótulo ficam no centro.
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { corDaSerie, cores, FONTE, tooltipBase } from '../graficos.js'

const props = defineProps({
  fatias: Array,
  total: Number,
  rotuloTotal: { type: String, default: 'vidas no SOC' },
  altura: { type: Number, default: 280 },
})

const opcao = computed(() => {
  const c = cores()
  return {
    aria: { enabled: true },
    textStyle: { fontFamily: FONTE },
    tooltip: { ...tooltipBase(c), trigger: 'item',
      formatter: (p) => `${p.marker} ${p.name}<br/><b>${p.value.toLocaleString('pt-BR')}</b> (${p.percent}%)` },
    legend: { bottom: 0, left: 'center', icon: 'roundRect', itemWidth: 12, itemHeight: 12, textStyle: { color: c.texto2, fontSize: 12 } },
    title: { text: (props.total ?? 0).toLocaleString('pt-BR'), subtext: props.rotuloTotal, left: 'center', top: '34%',
      textStyle: { color: c.texto, fontSize: 24, fontWeight: 700 }, subtextStyle: { color: c.fraco, fontSize: 12 } },
    series: [{
      type: 'pie', radius: ['52%', '76%'], center: ['50%', '45%'], avoidLabelOverlap: true, minAngle: 3,
      itemStyle: { borderColor: c.superficie, borderWidth: 2, borderRadius: 4 },
      label: { show: false }, labelLine: { show: false },
      data: props.fatias.map((f) => ({ name: f.nome, value: f.valor, itemStyle: { color: corDaSerie(f.cor) } })),
    }],
  }
})
</script>

<template>
  <v-chart :style="{ height: altura + 'px', width: '100%' }" :option="opcao" autoresize />
</template>
