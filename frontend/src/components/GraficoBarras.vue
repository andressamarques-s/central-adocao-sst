<script setup>
// Barras genéricas (um eixo só): verticais por mês ou horizontais por categoria, simples, lado a lado ou empilhadas.
// series = [{ nome, cor, valores, cores? }]. `cores` (opcional) pinta cada barra da série com a sua cor (ex.: status).
// Com uma série só não há legenda (o título do cartão nomeia).
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { corDaSerie, cores, FONTE, tooltipBase } from '../graficos.js'

const props = defineProps({
  categorias: Array,
  series: Array,
  empilhado: Boolean,
  horizontal: Boolean,
  altura: { type: Number, default: 260 },
  unidade: { type: String, default: '' },
  rotulos: Boolean,
})

// Valores da série; com `cores`, cada barra leva a sua cor. Nas horizontais a ordem é invertida (de cima para baixo)
function dadosDaSerie(s) {
  const pontos = s.cores ? s.valores.map((v, i) => ({ value: v, itemStyle: { color: corDaSerie(s.cores[i]) } })) : s.valores
  return props.horizontal ? [...pontos].reverse() : pontos
}

const opcao = computed(() => {
  const c = cores()
  const varias = props.series.length > 1
  const categorias = props.horizontal ? [...props.categorias].reverse() : props.categorias
  const eixoCategoria = {
    type: 'category', data: categorias,
    axisLabel: { color: props.horizontal ? c.texto2 : c.fraco, fontSize: props.horizontal ? 12 : 11, width: 220, overflow: 'truncate' },
    axisLine: { lineStyle: { color: c.eixo }, show: !props.horizontal }, axisTick: { show: false },
  }
  const eixoValor = { type: 'value', minInterval: 1, splitNumber: 4,
    axisLabel: { color: c.fraco, fontSize: 11, formatter: (v) => v.toLocaleString('pt-BR') },
    splitLine: { lineStyle: { color: c.grade } }, show: !(props.horizontal && props.rotulos) }
  return {
    aria: { enabled: true },
    textStyle: { fontFamily: FONTE },
    grid: { left: 4, right: props.rotulos ? 48 : 12, top: varias ? 32 : 8, bottom: 4, containLabel: true },
    legend: varias ? { top: 0, left: 0, icon: 'roundRect', itemWidth: 12, itemHeight: 12, textStyle: { color: c.texto2, fontSize: 12 } } : undefined,
    tooltip: { ...tooltipBase(c), trigger: 'axis', axisPointer: { type: 'shadow', shadowStyle: { color: c.grade, opacity: 0.4 } },
      valueFormatter: (v) => `${(v ?? 0).toLocaleString('pt-BR')}${props.unidade ? ' ' + props.unidade : ''}` },
    xAxis: props.horizontal ? eixoValor : eixoCategoria,
    yAxis: props.horizontal ? eixoCategoria : eixoValor,
    series: props.series.map((s) => ({
      name: s.nome, type: 'bar', stack: props.empilhado ? 'total' : undefined, barMaxWidth: props.horizontal ? 18 : 18,
      barGap: '15%',
      itemStyle: { color: corDaSerie(s.cor) || c.serie1, borderColor: props.empilhado ? c.superficie : undefined, borderWidth: props.empilhado ? 1 : 0,
        borderRadius: props.empilhado ? 0 : (props.horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]) },
      label: props.rotulos ? { show: true, position: props.horizontal ? 'right' : 'top', color: c.texto2, fontSize: 11,
        formatter: (p) => (p.value ? p.value.toLocaleString('pt-BR') : '') } : undefined,
      data: dadosDaSerie(s),
    })),
  }
})
</script>

<template>
  <v-chart :style="{ height: altura + 'px', width: '100%' }" :option="opcao" autoresize />
</template>
