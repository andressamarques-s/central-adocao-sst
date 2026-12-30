<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'

// Escolha de empresa/unidade com busca digitada (sem acento, por nome ou código). Substitui o <select>
// quando a lista é grande. `opcoes` = [{ valor, rotulo }]; `valor` vazio = "sem filtro" (texto em `vazio`).
const props = defineProps({
  modelValue: { type: String, default: '' },
  opcoes: { type: Array, default: () => [] },
  vazio: { type: String, default: 'Todas' },
  rotulo: { type: String, default: '' },
  desabilitado: { type: Boolean, default: false },
  semVazio: { type: Boolean, default: false },  // sem a opção de "nenhuma": a escolha é sempre uma das opções
  limpavel: { type: Boolean, default: false },  // mostra o "×" que desmarca a escolha e já abre a lista
  marcados: { type: Array, default: null },      // com uma lista aqui, marca várias: caixas, e a lista fica aberta
})
const emit = defineEmits(['update:modelValue', 'update:marcados'])

const texto = ref('')
const aberto = ref(false)
const ativo = ref(0)
const campo = ref(null)

const semAcento = (s) => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()

// Aceita {valor, rotulo}, {codigo, nome} (empresas, unidades) ou texto simples
const lista = computed(() => props.opcoes.map((o) => (typeof o === 'string'
  ? { valor: o, rotulo: o }
  : { valor: o.valor ?? o.codigo, rotulo: o.rotulo ?? o.nome })))

const escolhida = computed(() => lista.value.find((o) => o.valor === props.modelValue))
const rotuloAtual = computed(() => escolhida.value?.rotulo || '')

// Fechado mostra a escolha; aberto mostra o que a pessoa está digitando
watch([() => props.modelValue, () => props.opcoes], () => { if (!aberto.value) texto.value = rotuloAtual.value }, { immediate: true })

const filtradas = computed(() => {
  const termo = semAcento(texto.value).trim()
  const todas = props.semVazio ? lista.value : [{ valor: '', rotulo: props.vazio }, ...lista.value]
  if (!termo || texto.value === rotuloAtual.value) return todas
  return todas.filter((o) => o.valor && (semAcento(o.rotulo).includes(termo) || semAcento(o.valor).includes(termo)))
})

// A lista fica solta na tela (fixed) para não ser cortada por tabelas e caixas que rolam; acompanha o campo ao rolar a página
const estiloLista = ref({})
function posicionar() {
  if (!campo.value) return
  const r = campo.value.getBoundingClientRect()
  const abaixo = window.innerHeight - r.bottom - 12
  const emCima = abaixo < 160 && r.top > abaixo
  estiloLista.value = {
    left: `${r.left}px`, width: `${r.width}px`, maxHeight: `${Math.max(120, Math.min(280, emCima ? r.top - 12 : abaixo))}px`,
    ...(emCima ? { bottom: `${window.innerHeight - r.top + 4}px` } : { top: `${r.bottom + 4}px` }),
  }
}
watch(aberto, (v) => {
  const acao = v ? 'addEventListener' : 'removeEventListener'
  window[acao]('scroll', posicionar, true)
  window[acao]('resize', posicionar)
  if (v) posicionar()
})
onBeforeUnmount(() => { window.removeEventListener('scroll', posicionar, true); window.removeEventListener('resize', posicionar) })

function abrir() {
  if (props.desabilitado) return
  aberto.value = true
  ativo.value = 0
  campo.value?.select()
}

const marcado = (valor) => !!props.marcados?.includes(valor)
// "Marcar todas" vale para o que está aparecendo: com uma busca digitada, só o que foi encontrado
const marcarTodas = () => emit('update:marcados', [...new Set([...props.marcados, ...filtradas.value.map((o) => o.valor)])])

function escolher(opcao) {
  if (props.marcados) {
    emit('update:marcados', marcado(opcao.valor) ? props.marcados.filter((v) => v !== opcao.valor) : [...props.marcados, opcao.valor])
    return
  }
  aberto.value = false
  texto.value = opcao.valor ? opcao.rotulo : ''
  if (opcao.valor !== props.modelValue) emit('update:modelValue', opcao.valor)
}

function fechar() {
  aberto.value = false
  texto.value = rotuloAtual.value
}

function limpar() {
  texto.value = ''
  emit('update:modelValue', '')
  campo.value?.focus()
  abrir()
}

function teclado(e) {
  if (e.key === 'ArrowDown') { e.preventDefault(); aberto.value = true; ativo.value = Math.min(ativo.value + 1, filtradas.value.length - 1) }
  else if (e.key === 'ArrowUp') { e.preventDefault(); ativo.value = Math.max(ativo.value - 1, 0) }
  else if (e.key === 'Enter' && aberto.value) { e.preventDefault(); if (filtradas.value[ativo.value]) escolher(filtradas.value[ativo.value]) }
  else if (e.key === 'Escape') fechar()
}
</script>

<template>
  <div class="autocompletar" :class="{ 'com-limpar': limpavel && modelValue }">
    <input ref="campo" v-model="texto" type="text" role="combobox" autocomplete="off" :aria-label="rotulo"
           :aria-expanded="aberto" :disabled="desabilitado" :placeholder="vazio"
           @focus="abrir" @click="marcados && !aberto && abrir()" @input="aberto = true; ativo = 0" @keydown="teclado" @blur="fechar" />
    <button v-if="limpavel && modelValue && !desabilitado" type="button" class="limpar" :aria-label="`Limpar ${rotulo}`"
            :title="`Limpar ${rotulo}`" @mousedown.prevent @click.prevent="limpar">×</button>
    <ul v-if="aberto" class="lista" role="listbox" :aria-multiselectable="marcados ? 'true' : undefined" :style="estiloLista">
      <li v-if="marcados && filtradas.length" class="atalhos" role="presentation" @mousedown.prevent>
        <button type="button" tabindex="-1" @click="marcarTodas">{{ filtradas.length < lista.length ? (filtradas.length === 1 ? 'Marcar a encontrada' : `Marcar as ${filtradas.length} encontradas`) : 'Marcar todas' }}</button>
        <button v-if="marcados.length" type="button" tabindex="-1" @click="emit('update:marcados', [])">Limpar</button>
      </li>
      <li v-for="(o, i) in filtradas" :key="o.valor || 'vazio'" role="option" :aria-selected="marcados ? marcado(o.valor) : o.valor === modelValue"
          :class="{ ativo: i === ativo, sem: !o.valor, caixa: marcados }" @mousedown.prevent="escolher(o)" @mousemove="ativo = i">
        <input v-if="marcados" type="checkbox" :checked="marcado(o.valor)" tabindex="-1" aria-hidden="true" />{{ o.rotulo }}</li>
      <li v-if="!filtradas.length" class="nada">Nada encontrado</li>
    </ul>
  </div>
</template>

<style scoped>
.autocompletar { position: relative; min-width: min(300px, 100%); max-width: 420px; width: 100%; }
.autocompletar input { width: 100%; box-sizing: border-box; }
.com-limpar input { padding-right: 32px; }
.limpar { position: absolute; right: 4px; top: 50%; transform: translateY(-50%); border: none; background: none;
  padding: 0 8px; font-size: 18px; line-height: 1.4; color: var(--texto-2); cursor: pointer; }
.limpar:hover { color: var(--texto); }
.lista { position: fixed; z-index: 1100; overflow-y: auto; box-sizing: border-box; margin: 0; padding: 4px;
  list-style: none; background: var(--superficie, #fff); border: 1px solid var(--borda); border-radius: 10px; box-shadow: 0 8px 24px rgba(0, 0, 0, .12); }
.lista li { padding: 6px 10px; border-radius: 6px; font-size: 13px; cursor: pointer; }
.lista li.ativo { background: var(--superficie-2); }
.lista li.sem { color: var(--texto-2); }
.lista li[aria-selected='true'] { font-weight: 700; }
.nada { color: var(--texto-2); cursor: default !important; }
.lista li.caixa { display: flex; align-items: center; gap: 8px; }
.lista li.caixa input { width: 16px; height: 16px; min-height: 0; flex: none; margin: 0; padding: 0; pointer-events: none; }
.lista li.atalhos { display: flex; gap: 14px; cursor: default; border-bottom: 1px solid var(--borda); border-radius: 0; }
.atalhos button { background: none; border: 0; padding: 0; color: var(--destaque); font-weight: 700; font-size: 12px; cursor: pointer; }
</style>
