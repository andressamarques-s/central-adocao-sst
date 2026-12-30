<script setup>
// Ranking em barras do Painel (treinamentos, unidades, tipos de unidade). Mostra só os primeiros; "Ver todos" abre a lista
// completa numa caixa com rolagem (e busca, quando pedida), para a tela não ficar comprida como o relatório em PDF.
import { computed, ref } from 'vue'
import { nPct, PALETA_AREAS, PALETA_PRESENCA } from '../presenca.js'

const props = defineProps({
  itens: { type: Array, default: () => [] },       // [{ nome, qtd, pct, cor? }], já do maior para o menor
  limite: { type: Number, default: 8 },
  destaque: { type: Number, default: 0 },           // quantos primeiros ficam em laranja (como as 3 maiores unidades no relatório)
  comCor: Boolean,                                   // bolinha e barra na cor da área do item
  numerar: Boolean,                                  // 01, 02, 03… na frente do nome
  busca: Boolean,                                    // campo de busca quando a lista está aberta
  nomeDosItens: { type: String, default: 'itens' },
  selecionado: { type: String, default: '' },        // o item clicado (os outros ficam esmaecidos)
})
const emit = defineEmits(['escolher'])   // clique numa linha: o nome do item (clicar de novo tira a escolha)

const aberto = ref(false)
const termo = ref('')
const maior = computed(() => props.itens[0]?.qtd || 1)
const comPosicao = computed(() => props.itens.map((i, n) => ({ ...i, posicao: n + 1 })))
const lista = computed(() => {
  if (!aberto.value) return comPosicao.value.slice(0, props.limite)
  const t = termo.value.trim().toLowerCase()
  return t ? comPosicao.value.filter((i) => i.nome.toLowerCase().includes(t)) : comPosicao.value
})
const cor = (i) => (props.destaque && i.posicao <= props.destaque ? PALETA_PRESENCA[1] : props.comCor ? PALETA_AREAS[i.cor ?? 5] : PALETA_PRESENCA[0])
const sobra = computed(() => props.itens.length > props.limite)
</script>

<template>
  <div class="ranking">
    <input v-if="busca && aberto" v-model="termo" type="search" class="busca" :placeholder="`Buscar em ${nomeDosItens}`" :aria-label="`Buscar em ${nomeDosItens}`" />
    <ul :class="{ rolagem: aberto }">
      <li v-for="i in lista" :key="i.nome" class="item" :class="{ apagado: selecionado && selecionado !== i.nome, ativo: selecionado === i.nome }"
          role="button" tabindex="0" :aria-pressed="selecionado === i.nome" :title="`Filtrar a tela por ${i.nome}`"
          @click="emit('escolher', i.nome)" @keydown.enter.prevent="emit('escolher', i.nome)" @keydown.space.prevent="emit('escolher', i.nome)">
        <span v-if="numerar" class="pos">{{ String(i.posicao).padStart(2, '0') }}</span>
        <span v-if="comCor" class="ponto" :style="{ background: cor(i) }" aria-hidden="true" />
        <span class="nome" :title="i.nome">{{ i.nome }}</span>
        <span class="trilho" aria-hidden="true"><span :style="{ width: (i.qtd * 100 / maior) + '%', background: cor(i) }" /></span>
        <b class="qtd">{{ i.qtd.toLocaleString('pt-BR') }}</b>
        <span class="pct">{{ nPct(i.pct) }}</span>
      </li>
      <li v-if="!lista.length" class="fraco">Nada encontrado.</li>
    </ul>
    <button v-if="sobra" type="button" class="mais" :aria-expanded="aberto" @click="aberto = !aberto; termo = ''">
      {{ aberto ? 'Mostrar menos' : `Ver todos (${itens.length.toLocaleString('pt-BR')})` }}
    </button>
  </div>
</template>

<style scoped>
.ranking { display: flex; flex-direction: column; gap: 8px; }
ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
ul.rolagem { max-height: 320px; overflow-y: auto; padding-right: 6px; }
li { display: flex; align-items: center; gap: 10px; font-size: 13px; min-height: 28px; }
li.item { cursor: pointer; border-radius: 6px; padding: 0 4px; margin: 0 -4px; transition: opacity 0.12s; }
li.item:hover { background: var(--superficie-2); }
li.item:focus-visible { outline: 2px solid var(--marca); }
li.ativo { background: var(--superficie-2); box-shadow: inset 3px 0 0 var(--marca); }
li.apagado { opacity: 0.4; }
.pos { width: 20px; color: var(--texto-fraco); font-size: 11px; font-variant-numeric: tabular-nums; }
.ponto { width: 9px; height: 9px; border-radius: 50%; }
.nome { flex: 0 1 38%; min-width: 0; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.trilho { flex: 1; min-width: 40px; height: 10px; border-radius: 6px; background: var(--superficie-2); overflow: hidden; }
.trilho > span { display: block; height: 100%; border-radius: 6px; }
.qtd { width: 40px; text-align: right; font-variant-numeric: tabular-nums; }
.pct { width: 46px; color: var(--texto-fraco); font-size: 11px; text-align: right; font-variant-numeric: tabular-nums; }
.busca { width: 100%; box-sizing: border-box; }
.mais { align-self: flex-start; }
</style>