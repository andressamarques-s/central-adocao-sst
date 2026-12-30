<script setup>
// "Por área": rosca com o total no centro e a legenda ao lado. Cores pela posição da área, iguais às do relatório em PDF.
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { cores, FONTE, tooltipBase } from '../graficos.js'
import { corDaArea, nPct } from '../presenca.js'

const props = defineProps({ areas: { type: Array, default: () => [] }, total: { type: Number, default: 0 }, selecionado: { type: String, default: '' } })
const emit = defineEmits(['escolher'])   // clique numa fatia ou na legenda: a sigla da área

// Da área com mais presenças para a com menos (a cor continua a de cada área, igual à do relatório em PDF)
const ordenadas = computed(() => [...props.areas].sort((x, y) => y.qtd - x.qtd))

const opcao = computed(() => {
  const c = cores()
  return {
    aria: { enabled: true },
    textStyle: { fontFamily: FONTE },
    tooltip: { ...tooltipBase(c), trigger: 'item', formatter: (p) => `${p.name}<br/><b>${p.value.toLocaleString('pt-BR')}</b> · ${nPct(p.data.pct)}` },
    series: [{ type: 'pie', radius: ['58%', '84%'], center: ['50%', '50%'], avoidLabelOverlap: false, label: { show: false }, labelLine: { show: false },
      itemStyle: { borderColor: c.superficie, borderWidth: 2 },
      cursor: 'pointer', emphasis: { scale: false },
      data: ordenadas.value.map((a) => ({ name: a.nome ? `${a.sigla} – ${a.nome}` : a.sigla, sigla: a.sigla, value: a.qtd, pct: a.pct,
        itemStyle: { color: corDaArea(a), opacity: props.selecionado && props.selecionado !== a.sigla ? 0.3 : 1 } })) }],
  }
})
</script>

<template>
  <div class="area">
    <div class="rosca">
      <v-chart :option="opcao" autoresize @click="(p) => emit('escolher', p.data.sigla)" />
      <span class="centro">{{ total.toLocaleString('pt-BR') }}</span>
    </div>
    <ul>
      <li v-for="a in ordenadas" :key="a.sigla" class="item" :class="{ apagado: selecionado && selecionado !== a.sigla, ativo: selecionado === a.sigla }"
          role="button" tabindex="0" :aria-pressed="selecionado === a.sigla" @click="emit('escolher', a.sigla)"
          @keydown.enter.prevent="emit('escolher', a.sigla)" @keydown.space.prevent="emit('escolher', a.sigla)">
        <span class="ponto" :style="{ background: corDaArea(a) }" aria-hidden="true" />
        <div><b>{{ a.sigla }}<template v-if="a.nome"> – {{ a.nome }}</template></b>
          <div class="fraco">{{ a.qtd.toLocaleString('pt-BR') }} · {{ nPct(a.pct) }}</div></div>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.area { display: flex; align-items: center; gap: 20px; flex-wrap: wrap; }
.rosca { position: relative; width: 150px; height: 150px; flex: none; }
.rosca > :first-child { width: 100%; height: 100%; }
.centro { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font-size: 22px; font-weight: 800; pointer-events: none; }
ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; flex: 1; min-width: 180px; font-size: 13px; }
li { display: flex; gap: 8px; align-items: flex-start; }
li.item { cursor: pointer; border-radius: 6px; padding: 4px 6px; margin: -4px -6px; transition: opacity 0.12s; }
li.item:hover { background: var(--superficie-2); }
li.item:focus-visible { outline: 2px solid var(--marca); }
li.ativo { background: var(--superficie-2); box-shadow: inset 3px 0 0 var(--marca); }
li.apagado { opacity: 0.4; }
.ponto { width: 9px; height: 9px; border-radius: 50%; margin-top: 5px; flex: none; }
.fraco { font-size: 12px; }
</style>
