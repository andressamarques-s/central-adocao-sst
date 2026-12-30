<script setup>
// "Unidades sem treinamento": quantas unidades da lista ainda não têm nenhuma presença com treinamento (nos filtros da tela),
// quantas por campo e, abaixo, a lista delas para a equipe cobrar. Só mostra; não filtra a tela.
import { computed, ref } from 'vue'
import { nPct, PALETA_PRESENCA } from '../presenca.js'

const props = defineProps({
  dados: { type: Object, required: true },   // { esperadas, com, sem, pct, por_campo, lista }
  podeRelatorio: { type: Boolean, default: false },   // mostra o botão "Relatório" (a emissão fica na tela de Relatórios)
})
defineEmits(['relatorio'])

const aberta = ref(false)
const termo = ref('')
const maior = computed(() => props.dados.por_campo[0]?.qtd || 1)
const lista = computed(() => {
  const t = termo.value.trim().toLowerCase()
  return t ? props.dados.lista.filter((u) => u.nome.toLowerCase().includes(t) || u.campo.toLowerCase().includes(t)) : props.dados.lista
})
const grupos = computed(() => {
  const mapa = new Map()
  for (const u of lista.value) mapa.set(u.campo, [...(mapa.get(u.campo) || []), u.nome])
  return [...mapa].map(([campo, nomes]) => ({ campo, nomes }))
})
const feitas = computed(() => (props.dados.esperadas ? props.dados.com * 100 / props.dados.esperadas : 0))
</script>

<template>
  <div v-if="podeRelatorio && dados.sem" class="topo">
    <button type="button" class="primario" title="Abre a tela de Relatórios, onde o PDF e o Excel deste indicador são emitidos" @click="$emit('relatorio')">
      Gerar relatório
    </button>
  </div>
  <div class="sem">
    <div class="resumo">
      <div class="numero">
        <b>{{ dados.sem.toLocaleString('pt-BR') }}</b>
        <span>de {{ dados.esperadas.toLocaleString('pt-BR') }} {{ dados.esperadas === 1 ? 'unidade' : 'unidades' }} · {{ nPct(dados.pct) }}</span>
      </div>
      <div class="barra" role="img" :aria-label="`${dados.com} de ${dados.esperadas} unidades já têm treinamento`">
        <span :style="{ width: feitas + '%' }" />
      </div>
      <p class="fraco">{{ dados.com.toLocaleString('pt-BR') }} já têm treinamento no período · {{ dados.sem.toLocaleString('pt-BR') }} ainda não têm</p>
    </div>

    <div v-if="dados.por_campo.length" class="campos">
      <h3>Por campo</h3>
      <ul>
        <li v-for="c in dados.por_campo.slice(0, aberta ? undefined : 8)" :key="c.nome" :title="`${c.qtd} de ${c.total} unidades de ${c.nome}`">
          <span class="nome">{{ c.nome }}</span>
          <span class="trilho" aria-hidden="true"><span :style="{ width: (c.qtd * 100 / maior) + '%', background: PALETA_PRESENCA[3] }" /></span>
          <b class="qtd">{{ c.qtd.toLocaleString('pt-BR') }}</b>
          <span class="pct">de {{ c.total.toLocaleString('pt-BR') }}</span>
        </li>
      </ul>
    </div>
  </div>

  <div v-if="dados.sem" class="detalhe">
    <div class="acoes">
      <button type="button" class="mais" :aria-expanded="aberta" @click="aberta = !aberta; termo = ''">
        {{ aberta ? 'Esconder a lista' : `Ver as ${dados.sem.toLocaleString('pt-BR')} unidades` }}
      </button>
    </div>
    <template v-if="aberta">
      <input v-model="termo" type="search" class="busca" placeholder="Buscar unidade ou campo" aria-label="Buscar unidade ou campo" />
      <div class="rolagem">
        <section v-for="g in grupos" :key="g.campo">
          <h4>{{ g.campo }} <span class="fraco">· {{ g.nomes.length }}</span></h4>
          <ul><li v-for="n in g.nomes" :key="n">{{ n }}</li></ul>
        </section>
        <p v-if="!grupos.length" class="fraco">Nada encontrado.</p>
      </div>
    </template>
  </div>
  <p v-else class="fraco">Todas as unidades da lista já têm treinamento nos filtros escolhidos.</p>
</template>

<style scoped>
.topo { display: flex; justify-content: flex-end; margin-bottom: 4px; }
.sem { display: grid; grid-template-columns: minmax(220px, 1fr) minmax(280px, 2fr); gap: 24px; align-items: start; }
@media (max-width: 760px) { .sem { grid-template-columns: 1fr; } }
.numero { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.numero b { font-size: 60px; font-weight: 800; line-height: 1; }
.numero span { font-size: 15px; color: var(--texto-fraco); }
.barra { height: 8px; border-radius: 99px; background: var(--grade); margin: 12px 0 8px; overflow: hidden; }
.barra span { display: block; height: 100%; border-radius: 99px; background: #1fa89a; }
.resumo p { margin: 0; font-size: 12px; }
h3 { margin: 0 0 8px; font-size: 13px; color: var(--texto-fraco); font-weight: 600; }
ul { list-style: none; margin: 0; padding: 0; }
.campos ul { display: flex; flex-direction: column; gap: 4px; }
.campos li { display: flex; align-items: center; gap: 10px; font-size: 13px; min-height: 26px; }
.nome { width: 150px; flex: none; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.trilho { flex: 1; height: 8px; background: var(--superficie-2); border-radius: 99px; overflow: hidden; min-width: 40px; }
.trilho span { display: block; height: 100%; border-radius: 99px; }
.qtd { width: 36px; text-align: right; flex: none; }
.pct { width: 56px; flex: none; font-size: 12px; color: var(--texto-fraco); }
.detalhe { margin-top: 14px; display: flex; flex-direction: column; gap: 8px; }
.acoes { display: flex; gap: 20px; flex-wrap: wrap; }
.mais { align-self: flex-start; background: none; border: 0; padding: 4px 0; color: var(--marca); font-weight: 600; cursor: pointer; font-size: 13px; }
.mais:hover { text-decoration: underline; }
.busca { max-width: 320px; }
.rolagem { max-height: 360px; overflow-y: auto; padding-right: 6px; display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 12px 24px; }
h4 { margin: 0 0 4px; font-size: 13px; }
.rolagem li { font-size: 12.5px; padding: 2px 0; border-bottom: 1px solid var(--grade); }
.fraco { color: var(--texto-fraco); font-weight: 400; }
</style>
