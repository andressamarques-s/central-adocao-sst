<script setup>
// Um cartão do painel: desenha o gráfico (ou a tabela) descrito em `config`
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { cores } from '../../graficos.js'
import { dadosDoGrafico, GRUPOS } from './calculo.js'
import { opcaoDoGrafico } from './opcoes.js'

const props = defineProps({
  config: { type: Object, required: true },
  linhas: { type: Array, required: true },
  contexto: { type: Object, required: true },
  marcado: { type: String, default: '' }, // o que está escolhido neste gráfico (estado no mapa ou mês)
})
const emit = defineEmits(['escolher', 'editar'])

const tabela = computed(() => (props.config.tipo === 'tabela' ? dadosDoGrafico(props.config, props.linhas, props.contexto) : null))
const opcao = computed(() => (tabela.value ? null : opcaoDoGrafico(props.config, props.linhas, props.contexto, cores(), props.marcado)))
// Clique numa coluna, fatia ou estado: quem manda no filtro é o painel
function clicar(p) {
  if (props.config.tipo === 'medidor' || !p.name) return
  const grupo = props.config.tipo === 'mapa' ? 'estado' : props.config.grupo
  const metrica = props.config.metricas[props.config.dividir === 'treino' ? 0 : p.seriesIndex] || props.config.metricas[0]
  emit('escolher', { grupo, valor: p.name, metrica })
}
</script>

<template>
  <section class="h-cartao grafico" :style="{ gridColumn: `span ${config.col}` }">
    <header>
      <h2>{{ config.titulo }}</h2>
      <button type="button" class="editar" :aria-label="`Editar o gráfico ${config.titulo}`" @click="emit('editar')">✎ Editar</button>
    </header>
    <div v-if="tabela" class="rolagem">
      <table>
        <thead><tr><th>{{ GRUPOS[config.grupo].nome }}</th><th v-for="s in tabela.series" :key="s.nome" class="num">{{ s.nome }}</th></tr></thead>
        <tbody>
          <tr v-for="(c, i) in tabela.categorias" :key="c"><td>{{ c }}</td><td v-for="s in tabela.series" :key="s.nome" class="num">{{ s.valores[i] ?? '—' }}</td></tr>
        </tbody>
      </table>
    </div>
    <v-chart v-else class="desenho" :option="opcao" :update-options="{ notMerge: true }" autoresize @click="clicar" />
  </section>
</template>

<style scoped>
.grafico { min-width: 0; padding: 14px 16px; }
header { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; margin-bottom: 6px; }
h2 { font-size: 14px; margin: 0; color: var(--destaque); }
.editar { border: 1px solid var(--borda); background: var(--superficie); border-radius: 8px; cursor: pointer; font: inherit; font-size: 12px; font-weight: 700; color: var(--texto-fraco); padding: 3px 9px; white-space: nowrap; }
.editar:hover { color: var(--destaque); border-color: var(--destaque); }
.desenho { height: 300px; width: 100%; }
.rolagem { max-height: 300px; overflow: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th { position: sticky; top: 0; background: var(--superficie-2); text-align: left; font-size: 11px; text-transform: uppercase; color: var(--texto-fraco); }
th, td { padding: 7px 9px; border-bottom: 1px solid var(--borda); }
.num { text-align: right; }
</style>
