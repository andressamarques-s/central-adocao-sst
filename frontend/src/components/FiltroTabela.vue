<script setup>
// Filtro das tabelas, estilo planilha: um funil no título de cada coluna, que abre a caixa com
// ordenar, faixa e lista de valores (components/CaixaFiltroColuna.vue). A tabela vai dentro, usando as linhas que o slot devolve:
//   <FiltroTabela :linhas="lista" :colunas="colunas" v-slot="{ linhas }"> <table>… v-for="l in linhas" …</table> </FiltroTabela>
// O funil é colocado no <th> cuja palavra é igual ao `titulo` da coluna (se não houver, ao `rotulo`; sem acento nem maiúscula;
// setas de ordenação são ignoradas). Coluna sem título igual na tabela fica sem funil (no modo de desenvolvimento, o console avisa).
// Coluna: { rotulo, titulo?: texto do <th> (ou lista de textos) quando for diferente do rótulo; se vários <th> têm o mesmo texto, valem as colunas na ordem, valor: (linha) => texto | número | lista, tipo?: 'data' (valor AAAA-MM-DD) | 'num' (faixa de números)
// | 'busca' (só entra na busca, sem funil), ordem?: [textos] (ordem da lista; padrão alfabética), unico?: true (a caixa
// aceita um valor só: telas cuja exportação leva o filtro), semBusca?: true (não entra na busca geral; ex.: números e
// situação por módulo, senão buscar "ativo" traria quase tudo) }.
// O rótulo identifica o filtro: não repita.
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import CaixaFiltroColuna from './CaixaFiltroColuna.vue'
import { normalizar, opcoesDe, ordenarLinhas, passaColuna, preenchido } from '../filtroTabela.js'

const props = defineProps({
  linhas: { type: Array, required: true },
  colunas: { type: Array, required: true },
  // Com menos linhas que isto a barra e os funis não aparecem (tabelinhas de detalhe)
  minimo: { type: Number, default: 2 },
})
const estado = defineModel('estado', { type: Object, default: () => ({ busca: '', valores: {} }) })
const emit = defineEmits(['filtradas'])

const area = ref(null)
const ordem = ref(null)       // { rotulo, dir }: a ordem escolhida na caixa de uma coluna
const aberta = ref(null)      // { coluna, opcoes, x, y }: caixa aberta

const filtraveis = computed(() => props.colunas.filter((c) => c.tipo !== 'busca'))
const ativos = computed(() => filtraveis.value.filter((c) => preenchido(estado.value.valores[c.rotulo])))
const filtrando = computed(() => ativos.value.length > 0)
const mostrar = computed(() => props.linhas.length >= props.minimo || filtrando.value)

const filtradas = computed(() => {
  if (!filtrando.value) return props.linhas
  return props.linhas.filter((l) => ativos.value.every((c) => passaColuna(l, c, estado.value.valores[c.rotulo])))
})
const resultado = computed(() => {
  const coluna = ordem.value && props.colunas.find((c) => c.rotulo === ordem.value.rotulo)
  return coluna ? ordenarLinhas(filtradas.value, coluna, ordem.value.dir) : filtradas.value
})
watch(resultado, (lista) => emit('filtradas', lista), { immediate: true })

const contagem = computed(() => (filtrando.value ? `${filtradas.value.length.toLocaleString('pt-BR')} de ${props.linhas.length.toLocaleString('pt-BR')}` : ''))

function definir(rotulo, valor) {
  const valores = { ...estado.value.valores }
  if (preenchido(valor)) valores[rotulo] = valor
  else delete valores[rotulo]
  estado.value = { ...estado.value, valores }
}
const limparTudo = () => { estado.value = { busca: '', valores: {} }; ordem.value = null; aberta.value = null }
const marcada = (rotulo) => preenchido(estado.value.valores[rotulo]) || ordem.value?.rotulo === rotulo

// ---- Caixa de filtro de uma coluna ----
function abrir(rotulo, alvo) {
  if (aberta.value?.coluna.rotulo === rotulo) { aberta.value = null; return }
  const coluna = props.colunas.find((c) => c.rotulo === rotulo)
  if (!coluna) return
  const caixa = alvo.getBoundingClientRect()
  // As opções são as das linhas que passam pelos filtros das outras colunas (como na planilha)
  const outros = ativos.value.filter((c) => c.rotulo !== rotulo)
  const base = outros.length ? props.linhas.filter((l) => outros.every((c) => passaColuna(l, c, estado.value.valores[c.rotulo]))) : props.linhas
  larguraAoAbrir = window.innerWidth
  aberta.value = {
    coluna, opcoes: coluna.tipo === 'data' ? [] : opcoesDe(base, coluna),
    x: Math.max(8, Math.min(caixa.left, window.innerWidth - 280)), y: caixa.bottom + 4,
  }
}
function aplicar(pedido) { definir(aberta.value.coluna.rotulo, pedido); aberta.value = null }
function limparColuna() {
  const rotulo = aberta.value.coluna.rotulo
  definir(rotulo, '')
  if (ordem.value?.rotulo === rotulo) ordem.value = null
  aberta.value = null
}
function ordenar(dir) {
  const rotulo = aberta.value.coluna.rotulo
  ordem.value = ordem.value?.rotulo === rotulo && ordem.value.dir === dir ? null : { rotulo, dir }
  aberta.value = null
}
const dirDaAberta = computed(() => (ordem.value && ordem.value.rotulo === aberta.value?.coluna.rotulo ? ordem.value.dir : 0))

// Fecha ao clicar fora, rolar a página ou redimensionar a janela
function aoClicarFora(e) {
  if (aberta.value && !e.target.closest?.('.caixa') && !e.target.closest?.('.fx-btn')) aberta.value = null
}
// Só a largura conta: no celular o teclado muda a altura da janela e fecharia a caixa na hora de digitar
let larguraAoAbrir = 0
function fecharAoRedimensionar() { if (window.innerWidth !== larguraAoAbrir) aberta.value = null }
const fecharAoRolar = (e) => { if (aberta.value && !e.target.closest?.('.caixa')) aberta.value = null }

// ---- Funis nos títulos da tabela (o <th> é da tela; o botão é colocado aqui) ----
let agendado = 0
let observador = null
const SETAS = /[▲▼▴▾↑↓⇅↕]/g
const ICONE = '<svg viewBox="0 0 20 20" width="12" height="12" aria-hidden="true"><path d="M3 4h14l-5.5 6.5V16l-3-1.5v-4z" fill="currentColor"/></svg>'
const textoDoTitulo = (th) => [...th.childNodes].filter((n) => !(n.nodeType === 1 && n.classList.contains('fx-btn'))).map((n) => n.textContent).join('')
const titulosDe = (c) => [].concat(c.titulo ?? c.rotulo).map(normalizar)
const doMeuArea = (el) => el.closest('[data-filtro-area]') === area.value

function tirarFunil(th) {
  th.querySelectorAll(':scope > .fx-btn').forEach((b) => b.remove())
  th.classList.remove('fx-ativo')
}
function colocarFunis() {
  agendado = 0
  if (!area.value) return
  const titulos = [...area.value.querySelectorAll('thead th')].filter(doMeuArea)
  if (!mostrar.value) { titulos.forEach(tirarFunil); return }
  const achadas = new Set()
  const vistos = new Map()  // por tabela: quantos títulos com a mesma palavra já passaram ("Saíram" em dois grupos)
  for (const th of titulos) {
    const palavra = normalizar(textoDoTitulo(th).replace(SETAS, ''))
    const contagem = vistos.get(th.closest('table')) || vistos.set(th.closest('table'), new Map()).get(th.closest('table'))
    const vez = contagem.get(palavra) ?? 0
    contagem.set(palavra, vez + 1)
    const coluna = filtraveis.value.filter((c) => titulosDe(c).includes(palavra))[vez]
    if (!coluna) { tirarFunil(th); continue }
    achadas.add(coluna.rotulo)
    let botao = th.querySelector(':scope > .fx-btn')
    if (!botao) {
      botao = document.createElement('button')
      botao.type = 'button'
      botao.className = 'fx-btn'
      botao.setAttribute('aria-haspopup', 'dialog')
      botao.innerHTML = ICONE
      th.appendChild(botao)
    }
    botao.dataset.rotulo = coluna.rotulo
    botao.title = `Filtrar ${coluna.rotulo}`
    botao.setAttribute('aria-label', `Filtrar ${coluna.rotulo}`)
    th.classList.toggle('fx-ativo', marcada(coluna.rotulo))
  }
  // Ao desenvolver: coluna declarada que não achou o título na tabela fica sem funil. Dê a ela o `titulo` igual ao do <th>.
  if (import.meta.env.DEV && titulos.length) {
    const faltam = filtraveis.value.filter((c) => !achadas.has(c.rotulo)).map((c) => c.rotulo)
    if (faltam.length) console.warn('[FiltroTabela] colunas sem título igual na tabela (sem funil):', faltam)
  }
}
const agendar = () => { if (!agendado) agendado = requestAnimationFrame(colocarFunis) }
function aoClicarNoArea(e) {
  const botao = e.target.closest?.('.fx-btn')
  if (!botao || !doMeuArea(botao)) return
  e.stopPropagation()  // o título pode ter clique próprio (ordenar): o funil não deve disparar isso
  e.preventDefault()
  abrir(botao.dataset.rotulo, botao)
}

onMounted(() => {
  area.value.addEventListener('click', aoClicarNoArea, true)
  observador = new MutationObserver(agendar)
  observador.observe(area.value, { childList: true, subtree: true, characterData: true })
  document.addEventListener('pointerdown', aoClicarFora)
  window.addEventListener('scroll', fecharAoRolar, true)
  window.addEventListener('resize', fecharAoRedimensionar)
  colocarFunis()
})
onBeforeUnmount(() => {
  cancelAnimationFrame(agendado)
  observador?.disconnect()
  area.value?.removeEventListener('click', aoClicarNoArea, true)
  document.removeEventListener('pointerdown', aoClicarFora)
  window.removeEventListener('scroll', fecharAoRolar, true)
  window.removeEventListener('resize', fecharAoRedimensionar)
})
watch([() => props.colunas, estado, ordem, mostrar], agendar, { deep: true, flush: 'post' })
</script>

<template>
  <div v-if="mostrar && (filtrando || ordem || $slots.acoes)" class="filtro-tabela">
    <div class="barra">
      <span v-if="contagem" class="contagem" role="status">{{ contagem }}</span>
      <button v-if="filtrando || ordem" type="button" class="limpar" @click="limparTudo">Limpar todos os filtros</button>
      <slot name="acoes" />
    </div>
  </div>
  <div ref="area" class="filtro-area" data-filtro-area>
    <slot :linhas="resultado" :filtrando="filtrando" />
  </div>
  <p v-if="filtrando && !resultado.length && linhas.length" class="fraco nada">Nada encontrado com esses filtros.</p>
  <Teleport to="body">
    <CaixaFiltroColuna v-if="aberta" :key="aberta.coluna.rotulo" :coluna="aberta.coluna" :opcoes="aberta.opcoes"
                       :pedido="estado.valores[aberta.coluna.rotulo]" :dir-ordem="dirDaAberta" :x="aberta.x" :y="aberta.y"
                       @aplicar="aplicar" @limpar="limparColuna" @ordenar="ordenar" @fechar="aberta = null" />
  </Teleport>
</template>

<style scoped>
.nada { margin: 8px 0 0; font-size: 13px; }
.filtro-area { display: contents; }
.filtro-tabela { display: flex; flex-direction: column; gap: 8px; margin: 8px 0 10px; text-align: left; }
.barra { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.contagem { color: var(--texto-2); font-size: 12px; }
.limpar { background: none; border: 0; color: var(--destaque); font-size: 12px; font-weight: 600; padding: 3px 6px; }
</style>
