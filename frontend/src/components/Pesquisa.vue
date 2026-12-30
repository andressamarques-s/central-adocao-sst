<script setup>
// Pesquisa da barra do topo: as telas do menu (no navegador) e as empresas e unidades liberadas (no servidor)
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api.js'
import { telaLiberada } from '../sessao.js'

const props = defineProps({ telas: { type: Array, default: () => [] } })
const router = useRouter()

const termo = ref('')
const aberta = ref(false)
const marcado = ref(0)
const achados = ref({ empresas: [], unidades: [] })
const procurando = ref(false)

const simples = (texto) => texto.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim()

const resultados = computed(() => {
  const t = simples(termo.value)
  if (t.length < 2) return []
  const telas = props.telas.filter((x) => simples(x.rotulo).includes(t)).slice(0, 6)
  return [
    ...telas.map((x) => ({ chave: x.para, tipo: 'Telas', nome: x.rotulo, detalhe: x.grupo, para: x.para })),
    ...achados.value.empresas.map((e) => ({ chave: 'e' + e.codigo, tipo: 'Empresas', nome: e.nome, detalhe: '',
      para: `/empresa/${encodeURIComponent(e.codigo)}` })),
    ...achados.value.unidades.map((u) => ({ chave: `u${u.empresa}-${u.codigo}`, tipo: 'Unidades', nome: u.nome, detalhe: u.empresa_nome,
      para: `/empresa/${encodeURIComponent(u.empresa)}/unidade/${encodeURIComponent(u.codigo)}` })),
  ]
})

// Espera a pessoa parar de digitar; a resposta de um texto antigo não passa por cima da atual
let espera
watch(termo, (valor) => {
  marcado.value = 0
  achados.value = { empresas: [], unidades: [] }
  clearTimeout(espera)
  procurando.value = valor.trim().length >= 2 && telaLiberada('adocao')
  if (!procurando.value) return
  espera = setTimeout(async () => {
    const resposta = await api.pesquisar(valor.trim()).catch(() => null)
    if (valor !== termo.value) return
    if (resposta) achados.value = resposta
    procurando.value = false
  }, 300)
})

function fechar() {
  aberta.value = false
  termo.value = ''
}
function abrir(item) {
  fechar()
  document.activeElement?.blur()
  router.push(item.para)
}
function mover(passo) {
  if (!resultados.value.length) return
  marcado.value = (marcado.value + passo + resultados.value.length) % resultados.value.length
}
const escolher = () => resultados.value[marcado.value] && abrir(resultados.value[marcado.value])
</script>

<template>
  <div class="pesquisa" @focusout="(e) => !e.currentTarget.contains(e.relatedTarget) && (aberta = false)">
    <div class="campo">
      <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-4-4" /></svg>
      <input v-model="termo" type="search" role="combobox" aria-label="Pesquisar" placeholder="Pesquisar…" autocomplete="off"
             :aria-expanded="aberta && termo.trim().length >= 2" aria-controls="pesquisa-lista"
             @focus="aberta = true" @input="aberta = true" @keydown.down.prevent="mover(1)" @keydown.up.prevent="mover(-1)"
             @keydown.enter.prevent="escolher" @keydown.esc="fechar" />
    </div>
    <div v-if="aberta && termo.trim().length >= 2" id="pesquisa-lista" class="lista" role="listbox">
      <template v-for="(item, i) in resultados" :key="item.chave">
        <div v-if="item.tipo !== resultados[i - 1]?.tipo" class="titulo">{{ item.tipo }}</div>
        <button type="button" role="option" :aria-selected="i === marcado" :class="{ marcado: i === marcado }"
                @mouseenter="marcado = i" @mousedown.prevent @click="abrir(item)">
          <span>{{ item.nome }}</span><small v-if="item.detalhe">{{ item.detalhe }}</small>
        </button>
      </template>
      <p v-if="procurando">Procurando…</p>
      <p v-else-if="!resultados.length">Nada encontrado.</p>
    </div>
  </div>
</template>

<style scoped>
.pesquisa { position: relative; width: min(300px, 100%); color: var(--texto-fraco); }
.campo { position: relative; display: flex; align-items: center; }
.pesquisa svg { position: absolute; left: 12px; pointer-events: none; }
.pesquisa input { width: 100%; padding-left: 36px; border-color: var(--borda); border-radius: 10px; color: var(--texto); }
.lista { position: absolute; top: calc(100% + 6px); right: 0; width: min(380px, 90vw); max-height: min(420px, 70vh); overflow: auto; z-index: 50;
  background: var(--superficie); color: var(--texto); border: 1px solid var(--borda); border-radius: 12px; box-shadow: 0 12px 30px rgb(0 0 0 / 16%); padding: 6px; }
.titulo { font-size: 11px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--texto-2); padding: 8px 10px 4px; }
.lista button { display: flex; flex-direction: column; width: 100%; text-align: left; border: 0; border-radius: 8px; padding: 7px 10px; }
.lista button.marcado { background: var(--apoio-fundo); }
.lista small { color: var(--texto-fraco); }
.lista p { margin: 0; padding: 8px 10px; color: var(--texto-fraco); }
/* Celular: a lista usa a largura da barra inteira, para não sair da tela */
@media (max-width: 860px) {
  .pesquisa { position: static; flex: 1; }
  .lista { top: 100%; left: 16px; right: 16px; width: auto; }
}
</style>
