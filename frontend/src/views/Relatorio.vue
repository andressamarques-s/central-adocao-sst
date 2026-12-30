<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import FiltroPeriodo from '../components/FiltroPeriodo.vue'
import IconeMenu from '../components/IconeMenu.vue'
import { dataBr, periodoDaRota } from '../periodo.js'
import { pode } from '../sessao.js'

const route = useRoute()
const router = useRouter()

const periodo = computed(() => periodoDaRota(route.query))
const todasEmpresas = ref([])
const selecionadas = ref(new Set())
const unidades = ref([])            // as unidades que dá para escolher
const marcadas = ref(new Set())     // nenhuma marcada = todas
const busca = ref('')
const lista = ref(null)
const html = ref('')
const quadro = ref(null)
const altura = ref(1200)
const carregando = ref(false)
const erro = ref('')

// Empresas e unidades escolhidas ficam na URL (?empresas=1&unidades=10): o link pode ser compartilhado
const daRota = computed(() => (route.query.empresas || '').split(',').filter(Boolean))
const unidadesDaRota = computed(() => (route.query.unidades || '').split(',').filter(Boolean))

onMounted(async () => {
  try {
    todasEmpresas.value = (await api.empresas()).empresas
  } catch (e) {
    erro.value = e.message
  }
})

watch(daRota, (codigos) => { selecionadas.value = new Set(codigos) }, { immediate: true })
watch(unidadesDaRota, (codigos) => { marcadas.value = new Set(codigos) }, { immediate: true })

// A lista de unidades só aparece com uma empresa marcada
const unica = computed(() => (selecionadas.value.size === 1 ? [...selecionadas.value][0] : ''))
watch(unica, async (codigo) => {
  unidades.value = []
  // Outra empresa: esquece as unidades (a não ser que seja a do endereço)
  marcadas.value = new Set(codigo && codigo === route.query.empresas ? unidadesDaRota.value : [])
  if (!codigo) return
  try {
    const resposta = await api.relatorioUnidades(codigo)
    if (unica.value === codigo) unidades.value = resposta.unidades
  } catch (e) {
    erro.value = e.message
  }
}, { immediate: true })

// Traz a empresa escolhida para o alto da lista, para as unidades dela ficarem à vista
watch([unidades, todasEmpresas], () => {
  const item = lista.value?.querySelector('li.marcada')
  if (unidades.value.length && item) lista.value.scrollTop = item.offsetTop
}, { flush: 'post' })

async function carregar() {
  if (!daRota.value.length) { html.value = ''; return }
  carregando.value = true
  erro.value = ''
  try {
    html.value = await api.relatorioHtml({ ...periodo.value, empresas: daRota.value, unidades: unidadesDaRota.value })
  } catch (e) {
    erro.value = e.message === 'Erro 404' ? 'Alguma empresa ou unidade escolhida não está liberada para o seu usuário.' : e.message
  } finally {
    carregando.value = false
  }
}
watch([daRota, unidadesDaRota, periodo], carregar, { immediate: true })

const filtradas = computed(() => {
  const termo = busca.value.trim().toLowerCase()
  return todasEmpresas.value.filter((e) => !termo || e.nome.toLowerCase().includes(termo) || e.codigo.includes(termo))
})
// Empresa vista só em algumas unidades não entra no relatório cruzado: fica sozinha
const parcial = (codigo) => todasEmpresas.value.find((e) => e.codigo === codigo)?.acesso === 'unidades'
function alternar(codigo) {
  let s = new Set(selecionadas.value)
  if (s.has(codigo)) s.delete(codigo)
  else if (parcial(codigo) || [...s].some(parcial)) s = new Set([codigo])
  else s.add(codigo)
  selecionadas.value = s
}
function marcarFiltradas(marcar) {
  const s = new Set([...selecionadas.value].filter((c) => !parcial(c)))
  for (const e of filtradas.value) if (e.acesso === 'inteira') marcar ? s.add(e.codigo) : s.delete(e.codigo)
  selecionadas.value = s
}
function alternarUnidade(codigo) {
  const s = new Set(marcadas.value)
  s.has(codigo) ? s.delete(codigo) : s.add(codigo)
  marcadas.value = s
}
const paraGerar = computed(() => (unica.value ? [...marcadas.value] : []))
function gerar() {
  router.replace({ query: { ...route.query, empresas: [...selecionadas.value].join(',') || undefined,
                            unidades: paraGerar.value.join(',') || undefined } })
}
function mudarPeriodo(p) {
  router.replace({ query: { ...route.query, ...p } })
}
const urlPdf = computed(() => api.urlRelatorioPdf({ ...periodo.value, empresas: daRota.value, unidades: unidadesDaRota.value }))
const juntar = (lista) => [...lista].sort().join(',')
const mudou = computed(() => juntar(selecionadas.value) !== juntar(daRota.value) || juntar(paraGerar.value) !== juntar(unidadesDaRota.value))
const quantas = (n, uma, varias) => `${n} ${n === 1 ? uma : varias}`
const emUnidades = (n) => quantas(n, 'unidade', 'unidades')
const emEmpresas = (n) => quantas(n, 'empresa', 'empresas')
const rotuloGerar = computed(() => (paraGerar.value.length ? emUnidades(paraGerar.value.length) : emEmpresas(selecionadas.value.size)))
// O que está marcado agora
const escopo = computed(() => {
  const empresas = emEmpresas(selecionadas.value.size)
  if (!unica.value) return empresas
  return `${empresas} · ${paraGerar.value.length ? emUnidades(paraGerar.value.length) : 'todas as unidades'}`
})
// O que o relatório na tela mostra (o endereço), com os nomes quando são poucas unidades
const escopoGerado = computed(() => {
  const codigos = unidadesDaRota.value
  if (!codigos.length) return emEmpresas(daRota.value.length)
  const nomes = unica.value === daRota.value[0] ? unidades.value.filter((u) => codigos.includes(u.codigo)).map((u) => u.nome) : []
  return emUnidades(codigos.length) + (nomes.length === codigos.length && nomes.length <= 2 ? ` (${nomes.join(', ')})` : '')
})

// O quadro cresce até a altura do relatório: a rolagem é a da página
function ajustarAltura() {
  const doc = quadro.value?.contentDocument
  if (doc) altura.value = doc.documentElement.scrollHeight + 8
}
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>Relatório de adoção</h1>
        <p class="subtitulo">Escolha uma empresa ou várias (relatório cruzado), as unidades e o período.</p>
      </div>
      <div class="botoes">
        <button type="button" class="primario gerar" :disabled="!selecionadas.size" @click="gerar">
          <IconeMenu nome="grafico" /> Gerar relatório ({{ rotuloGerar }})
        </button>
        <a v-if="html && !carregando && pode('relatorio', 'exportar')" class="botao-pdf" :href="urlPdf">
          <IconeMenu nome="baixar" /> Exportar PDF
        </a>
      </div>
    </div>

    <div class="cartao barra">
      <FiltroPeriodo :inicio="periodo.inicio" :fim="periodo.fim" @mudar="mudarPeriodo" />
      <span v-if="selecionadas.size" class="escopo">Escolhido: <b>{{ escopo }}</b></span>
    </div>

    <div class="grade">
      <aside class="cartao escolha">
        <div class="titulo">
          <h2>Empresas e unidades</h2>
          <span v-if="selecionadas.size" class="selo">{{ quantas(selecionadas.size, 'selecionada', 'selecionadas') }}</span>
        </div>
        <div class="busca">
          <IconeMenu nome="busca" />
          <input v-model="busca" type="search" placeholder="Buscar por nome ou código" aria-label="Buscar empresa" />
        </div>
        <div class="acoes">
          <button type="button" class="link" @click="marcarFiltradas(true)">Marcar {{ busca ? 'as filtradas' : 'todas' }}</button>
          <span class="fraco">·</span>
          <button type="button" class="link" @click="marcarFiltradas(false)">Desmarcar</button>
        </div>
        <ul ref="lista" class="lista">
          <li v-for="e in filtradas" :key="e.codigo" :class="{ marcada: selecionadas.has(e.codigo) }">
            <label>
              <input type="checkbox" :checked="selecionadas.has(e.codigo)" @change="alternar(e.codigo)" />
              <span>{{ e.nome }}<small class="fraco">Código {{ e.codigo }}</small></span>
            </label>
            <div v-if="unica === e.codigo && unidades.length" class="ramo">
              <p class="fraco">{{ marcadas.size ? `${marcadas.size} de ${unidades.length} unidades` : 'Todas as unidades' }}</p>
              <ul>
                <li v-for="u in unidades" :key="u.codigo">
                  <label>
                    <input type="checkbox" :checked="marcadas.has(u.codigo)" @change="alternarUnidade(u.codigo)" />
                    <span>{{ u.nome }}</span>
                  </label>
                </li>
              </ul>
            </div>
          </li>
        </ul>
      </aside>

      <section class="resultado">
        <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
        <p v-else-if="carregando" class="fraco">Gerando relatório…</p>
        <div v-else-if="!html" class="cartao vazio">
          <h2>Nenhuma empresa escolhida</h2>
          <p class="fraco">Marque uma ou mais empresas ao lado e clique em "Gerar relatório".</p>
        </div>

        <div v-if="html && !carregando" class="cartao previa">
          <div class="previa-cab">
            <h2>Pré-visualização do {{ daRota.length > 1 ? 'relatório cruzado' : 'relatório' }}</h2>
            <p class="fraco">Período: {{ dataBr(periodo.inicio) }} a {{ dataBr(periodo.fim) }} · {{ escopoGerado }}</p>
            <p v-if="mudou" class="aviso">A seleção mudou: clique em "Gerar relatório" para atualizar.</p>
          </div>
          <iframe ref="quadro" class="quadro" title="Relatório de adoção" :srcdoc="html" :style="{ height: altura + 'px' }" @load="ajustarAltura" />
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped>
.cabecalho { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; margin-bottom: 4px; }
.botoes { display: flex; gap: 8px; flex-wrap: wrap; }
.botoes .gerar, .botao-pdf { display: inline-flex; align-items: center; gap: 6px; font-weight: 700; padding: 9px 16px; border-radius: 8px; }
.botoes .gerar:disabled { opacity: .5; cursor: default; }
.botao-pdf { background: var(--marca-escura); color: #fff; }
.botao-pdf:hover { text-decoration: none; background: var(--marca); }
.barra { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; padding: 10px 14px; margin-bottom: 16px; }
.escopo { background: var(--superficie-2); color: var(--texto-2); border-radius: 8px; padding: 6px 10px; font-size: 13px; }
.grade { display: grid; grid-template-columns: minmax(0, 320px) minmax(0, 1fr); gap: 16px; align-items: start; }
@media (max-width: 1000px) { .grade { grid-template-columns: 1fr; } }
.escolha { position: sticky; top: 16px; display: flex; flex-direction: column; gap: 8px; max-height: calc(100vh - 32px); }
.escolha h2 { font-size: 14px; white-space: nowrap; }
.titulo { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.selo { background: var(--superficie-2); color: var(--destaque); font-weight: 700; font-size: 12px; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }
.busca { position: relative; }
.busca svg { position: absolute; left: 10px; top: 50%; transform: translateY(-50%); color: var(--texto-fraco); }
.busca input { width: 100%; box-sizing: border-box; padding-left: 34px; }
.acoes { display: flex; gap: 8px; align-items: center; }
.link { border: 0; background: none; padding: 2px 0; font-size: 12px; color: var(--destaque); }
.lista { position: relative; list-style: none; margin: 0; padding: 0; overflow-y: auto; flex: 1; min-height: 220px; border-top: 1px solid var(--grade); }
.lista label { display: flex; gap: 8px; align-items: flex-start; padding: 6px 4px; font-size: 13px; cursor: pointer; border-radius: 6px; }
.lista label:hover, .lista li.marcada > label { background: var(--superficie-2); }
.lista input { margin-top: 2px; padding: 0; }
.lista small { display: block; font-size: 11px; }
.ramo { margin: 0 0 6px 10px; padding-left: 12px; border-left: 2px solid var(--grade); }
.ramo p { margin: 4px 0 2px 4px; font-size: 11px; }
.ramo ul { list-style: none; margin: 0; padding: 0; }
.resultado { min-width: 0; }
.vazio h2 { font-size: 16px; }
.previa { padding: 0; overflow: hidden; }
.previa-cab { padding: 12px 16px; border-bottom: 1px solid var(--grade); }
.previa-cab h2 { font-size: 15px; }
.previa-cab p { margin: 2px 0 0; font-size: 12px; }
.previa-cab .aviso { color: var(--destaque); font-weight: 700; }
.quadro { width: 100%; border: 0; background: var(--fundo-e9eef3); display: block; }
</style>
