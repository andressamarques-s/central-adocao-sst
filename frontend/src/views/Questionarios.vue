<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import FiltroPeriodo from '../components/FiltroPeriodo.vue'
import Autocompletar from '../components/Autocompletar.vue'
import GraficoBarras from '../components/GraficoBarras.vue'
import { dataBr, periodoDaRota } from '../periodo.js'
import { pode, sessao, telaLiberada } from '../sessao.js'
import { pendenciasDe, PRIORIDADES } from '../questionarios-gestao/dados.js'
import PainelDetalhes from '../questionarios-gestao/PainelDetalhes.vue'
import PendenciasQuestionarios from '../questionarios-gestao/PendenciasQuestionarios.vue'

const route = useRoute()
const router = useRouter()
const COR = { azul: '#00558C', ok: '#0ca30c', pendente: '#b9cadb' }
const SITUACOES = { 'EM ANDAMENTO': ['Em andamento', 'at'], ENCERRADO: ['Encerrado', 'cz'], PREVISTO: ['Previsto', 'az'] }

const periodo = computed(() => periodoDaRota(route.query))
const empresa = computed(() => route.query.empresa || '')
const unidade = computed(() => route.query.unidade || '')
const empresas = ref([])
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')
// Busca e filtros da tabela (components/FiltroTabela.vue)
const filtro = ref({ busca: '', valores: {} })
const lista = ref([])

onMounted(async () => {
  try {
    empresas.value = (await api.empresas()).empresas
  } catch (e) {
    erro.value = e.message
  }
})

async function carregar() {
  carregando.value = true
  erro.value = ''
  try {
    dados.value = await api.questionarios({ ...periodo.value, empresa: empresa.value, unidade: unidade.value })
  } catch (e) {
    erro.value = e.message === 'Erro 404' ? 'Empresa não encontrada ou sem acesso para o seu usuário.' : e.message
  } finally {
    carregando.value = false
  }
}
watch([empresa, unidade, periodo], carregar, { immediate: true })

// Acompanhamento da equipe (detalhes, histórico e pendências): só para quem tem a permissão. Os demais veem a tela sem isso
const acompanha = computed(() => sessao.equipe && telaLiberada('gestao_questionarios'))
const acompanhamento = ref([])
const erroAcompanhamento = ref('')
const aba = ref('geral')
const aberto = ref(null) // questionário aberto no painel de detalhes
let pedido = 0 // filtro trocado no meio da busca: só a resposta mais nova vale
async function carregarAcompanhamento() {
  const este = ++pedido
  erroAcompanhamento.value = ''
  if (!acompanha.value) return
  try {
    const resposta = await api.gqLista({ ...periodo.value, empresa: empresa.value, unidade: unidade.value })
    if (este === pedido) acompanhamento.value = resposta
  } catch (e) {
    if (este === pedido) {
      acompanhamento.value = []
      erroAcompanhamento.value = `Não foi possível ler o acompanhamento da equipe: ${e.message}`
    }
  }
}
watch([empresa, unidade, periodo, acompanha], carregarAcompanhamento, { immediate: true })

const porChave = computed(() => new Map(acompanhamento.value.map((a) => [`${a.empresaCodigo}|${a.codigo}`, a])))
const detalhesDe = (q) => porChave.value.get(`${q.empresa_codigo}|${q.codigo}`)

const totalPendencias = computed(() => acompanhamento.value.filter((q) => pendenciasDe(q).length).length)
const filtroPendencias = ref({ busca: '', valores: {} })
const pendentes = ref([])
const COLUNAS_PENDENCIAS = [
  { rotulo: 'Prioridade', valor: (q) => PRIORIDADES[q.prioridade] || 'Sem prioridade', lista: true, ordem: [...Object.values(PRIORIDADES), 'Sem prioridade'] },
  { rotulo: 'Empresa e questionário', valor: (q) => [q.empresa, q.nome, q.codigo] },
  { rotulo: 'Pendências', valor: (q) => pendenciasDe(q).map((c) => c.curto), lista: true },
  { rotulo: 'Próxima ação', valor: (q) => q.proximaAcao },
  { rotulo: 'Prazo', valor: (q) => q.prazo, tipo: 'data' },
  // Sem título na tabela: só entram na busca
]

function mudar(campos) {
  router.replace({ query: { ...route.query, ...campos } })
}

const ind = computed(() => dados.value?.indicadores)
const num = (v) => (v ?? 0).toLocaleString('pt-BR')
// null = o questionário alcança unidades que a pessoa não vê
const total = (v) => (v === null ? '—' : num(v))
const pct = (v) => (v === null || v === undefined ? '—' : `${Math.round(v)}%`)
// Colunas do filtro: o Excel repete as mesmas contas no servidor (core/questionarios.py, filtrar_linhas)
const COLUNAS = [
  { rotulo: 'Empresa', valor: (q) => q.empresa, campo: 'empresa', unico: true },
  { rotulo: 'Código', titulo: 'Cód.', valor: (q) => q.codigo, campo: 'codigo', unico: true },
  { rotulo: 'Questionário', valor: (q) => q.nome, campo: 'nome', unico: true },
  { rotulo: 'Modelo', valor: (q) => q.modelo, campo: 'modelo', unico: true },
  { rotulo: 'Público', valor: (q) => q.publico, campo: 'publico', unico: true },
  { rotulo: 'Período', valor: (q) => q.inicio, tipo: 'data', campo: 'inicio' },
  { rotulo: 'Situação', valor: (q) => SITUACOES[q.situacao]?.[0], lista: true, unico: true },
  { rotulo: 'Enviados', valor: (q) => q.gerados, tipo: 'num', campo: 'gerados', unico: true, semBusca: true },
  { rotulo: 'Respondidos', valor: (q) => q.respondidos, tipo: 'num', campo: 'respondidos', unico: true, semBusca: true },
  { rotulo: 'Sem resposta', valor: (q) => q.pendentes, tipo: 'num', campo: 'pendentes', unico: true, semBusca: true },
  { rotulo: 'Respostas', valor: (q) => (q.respostas_pct == null ? null : Math.round(q.respostas_pct * 10) / 10), tipo: 'num', campo: 'respostas_pct', unico: true, semBusca: true },
]
// Excel com os mesmos filtros que estão na tela
const urlExcel = computed(() => {
  const pedidos = {}
  for (const { rotulo, campo, tipo } of COLUNAS) {
    const v = filtro.value.valores[rotulo]
    if (!campo || !v) continue
    if (tipo === 'num' || tipo === 'data') {
      // Faixa: ">=" e "<=" juntos por ";" (um valor escolhido na lista é a faixa dele mesmo)
      pedidos[`f_${campo}`] = [v.igual && `>=${v.igual}`, v.igual && `<=${v.igual}`, v.de && `>=${v.de}`, v.ate && `<=${v.ate}`].filter(Boolean).join(';')
    } else {
      // "=" escolhido na lista (igual); "~" digitado (contém)
      pedidos[`f_${campo}`] = typeof v === 'object' ? `=${v.igual}` : `~${v}`
    }
  }
  const situacao = Object.keys(SITUACOES).find((k) => SITUACOES[k][0] === filtro.value.valores['Situação']?.igual)
  return api.urlQuestionariosExcel({ ...periodo.value, empresa: empresa.value, unidade: unidade.value,
    situacao, busca: filtro.value.busca.trim(), colunas: pedidos })
})
// Gráfico: por empresa quando "Todas"; por questionário quando uma empresa está escolhida
const grupos = computed(() => {
  if (!dados.value) return []
  if (empresa.value) {
    return dados.value.questionarios.filter((q) => q.gerados).slice(0, 15)
      .map((q) => ({ nome: `${q.codigo} · ${q.nome}`, respondidos: q.respondidos, pendentes: q.gerados - q.respondidos }))
  }
  return dados.value.por_empresa.filter((e) => e.gerados).slice(0, 15)
    .map((e) => ({ nome: e.empresa, respondidos: e.respondidos, pendentes: e.gerados - e.respondidos }))
})
function classeRespostas(p) {
  if (p === null) return 'cz'
  return p >= 70 ? 'ok' : p >= 40 ? 'at' : 'cr'
}
</script>

<template>
  <main class="pagina">
    <router-link v-if="unidade && telaLiberada('adocao')" :to="{ path: `/empresa/${empresa}/unidade/${unidade}`, query: { inicio: periodo.inicio, fim: periodo.fim } }" class="voltar">← Voltar à unidade</router-link>
    <router-link v-else-if="empresa && telaLiberada('adocao')" :to="{ path: `/empresa/${empresa}`, query: { inicio: periodo.inicio, fim: periodo.fim } }" class="voltar">← Voltar à empresa</router-link>

    <div class="cabecalho">
      <div>
        <h1>Questionários</h1>
        <p class="subtitulo">Questionários digitais (riscos psicossociais) e respostas.</p>
      </div>
      <div class="filtros">
        <label>
          <span class="fraco">Empresa</span>
          <Autocompletar :model-value="empresa" :opcoes="empresas" vazio="Todas" rotulo="Empresa" limpavel
            @update:model-value="v => mudar({ empresa: v || undefined, unidade: undefined })" />
        </label>
        <FiltroPeriodo :inicio="periodo.inicio" :fim="periodo.fim" @mudar="mudar" />
      </div>
    </div>

    <p v-if="dados?.filtro?.unidade" class="filtro-unidade">
      Unidade: <b>{{ dados.filtro.unidade.nome }}</b> (questionários enviados a ela ou a todos os funcionários<template v-if="!dados.so_algumas_unidades">; os totais são do questionário inteiro</template>)
      <button type="button" class="fantasma" @click="mudar({ unidade: undefined })">✕ ver a empresa inteira</button>
    </p>
    <p v-if="dados?.indicadores.publico_nao_lido" class="fraco aviso">
      {{ dados.indicadores.publico_nao_lido }} questionário(s) ainda sem o público lido pelo robô: aparecem como "Não lido" e não entram no filtro por unidade.
    </p>

    <p v-if="ind?.sem_dado_por_unidade" class="fraco aviso">
      {{ num(ind.sem_dado_por_unidade) }} questionário(s) sem dado por unidade: foram enviados também a outras unidades e ficam fora das somas.
    </p>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !dados" class="fraco">Carregando…</p>
    <p v-if="erroAcompanhamento" class="erro" role="alert">{{ erroAcompanhamento }}</p>

    <div v-if="acompanha" class="abas" role="tablist">
      <button type="button" role="tab" :aria-selected="aba === 'geral'" :class="{ ativa: aba === 'geral' }" @click="aba = 'geral'">Visão geral</button>
      <button type="button" role="tab" :aria-selected="aba === 'pendencias'" :class="{ ativa: aba === 'pendencias' }" @click="aba = 'pendencias'">Pendências ({{ num(totalPendencias) }})</button>
    </div>

    <template v-if="aba === 'pendencias'">
      <FiltroTabela v-model:estado="filtroPendencias" :linhas="acompanhamento" :colunas="COLUNAS_PENDENCIAS"
                    @filtradas="pendentes = $event">
        <PendenciasQuestionarios :linhas="pendentes" @abrir="(q) => (aberto = q)" />
      </FiltroTabela>
    </template>

    <template v-else-if="dados">
      <section class="grade-kpi" :class="{ atualizando: carregando }">
        <div class="cartao kpi"><div class="rotulo">Questionários</div><div class="valor">{{ num(ind.questionarios) }}</div>
          <div class="nota">{{ num(ind.em_andamento) }} em andamento · {{ num(ind.encerrados) }} encerrados<template v-if="ind.previstos"> · {{ num(ind.previstos) }} previstos</template><template v-if="!empresa"> · {{ num(ind.empresas) }} empresas</template></div></div>
        <div class="cartao kpi"><div class="rotulo">Links enviados</div><div class="valor">{{ total(ind.gerados) }}</div><div class="nota">convites gerados aos funcionários</div></div>
        <div class="cartao kpi"><div class="rotulo">Respostas</div><div class="valor">{{ pct(ind.respostas_pct) }}</div>
          <div class="barra" v-if="ind.respostas_pct !== null"><i :style="{ width: ind.respostas_pct + '%' }"></i></div>
          <div class="nota">{{ total(ind.respondidos) }} respondidos</div></div>
        <div class="cartao kpi"><div class="rotulo">Sem resposta</div><div class="valor">{{ total(ind.pendentes) }}</div><div class="nota">links ainda pendentes</div></div>
      </section>

      <div class="duas bloco" :class="{ atualizando: carregando }">
        <section class="cartao">
          <h2>{{ empresa ? 'Respostas por questionário' : 'Respostas por empresa' }}</h2>
          <p class="subtitulo">Respondidos e sem resposta. {{ empresa ? 'Os 15 mais recentes.' : 'As 15 empresas com mais links enviados.' }}</p>
          <GraficoBarras horizontal empilhado :altura="Math.max(160, grupos.length * 30 + 60)" :categorias="grupos.map((g) => g.nome)" unidade="links"
                         :series="[{ nome: 'Respondidos', cor: COR.ok, valores: grupos.map((g) => g.respondidos) },
                                   { nome: 'Sem resposta', cor: COR.pendente, valores: grupos.map((g) => g.pendentes) }]" />
        </section>
        <section class="cartao">
          <h2>Questionários por modelo</h2>
          <p class="subtitulo">{{ num(ind.anonimos) }} de {{ num(ind.questionarios) }} são anônimos (o SOC não informa quem respondeu).</p>
          <GraficoBarras horizontal rotulos :altura="Math.max(140, dados.modelos.length * 34 + 30)" :categorias="dados.modelos.map((m) => m.modelo)"
                         unidade="questionários" :series="[{ nome: 'Questionários', cor: COR.azul, valores: dados.modelos.map((m) => m.qtd) }]" />
        </section>
      </div>

      <section class="cartao bloco" :class="{ atualizando: carregando }">
        <div class="barra-tabela">
          <h2>Questionários</h2>
          <div class="filtros">
            <a v-if="lista.length && !carregando && pode('questionarios', 'exportar')" class="botao-excel" :href="urlExcel" download
               title="Baixa os questionários que estão na tabela, com os filtros da tela">Exportar Excel ({{ num(lista.length) }})</a>
          </div>
        </div>
        <FiltroTabela v-model:estado="filtro" :linhas="dados.questionarios" :colunas="COLUNAS"
                      @filtradas="lista = $event">
          <div class="tabela-rolagem lista">
            <table class="tabela-azul" :class="{ apertada: acompanha }">
              <thead><tr><th v-if="!empresa">Empresa</th><th>Cód.</th><th>Questionário</th><th>Modelo</th><th>Público</th><th>Período</th><th>Situação</th>
                <th class="num">Enviados</th><th class="num">Respondidos</th><th class="num">Sem resposta</th><th class="num">Respostas</th>
                <th v-if="acompanha" class="fixa"><span class="so-leitor">Detalhes</span></th></tr></thead>
              <tbody>
                <tr v-for="q in lista" :key="q.empresa + q.codigo">
                  <td v-if="!empresa">{{ q.empresa }}</td><td class="numero">{{ q.codigo }}</td><td>{{ q.nome }}</td><td>{{ q.modelo }}</td><td class="publico" :class="{ fraco: q.publico === 'Não lido' }">{{ q.publico }}</td>
                  <td class="numero">{{ dataBr(q.inicio) }} – {{ dataBr(q.fim) }}</td>
                  <td><span class="pill" :class="SITUACOES[q.situacao][1]">{{ SITUACOES[q.situacao][0] }}</span></td>
                  <td v-if="q.sem_dado_por_unidade" colspan="4" class="fraco">Sem dado por unidade</td>
                  <template v-else>
                    <td class="num numero">{{ num(q.gerados) }}</td><td class="num numero">{{ num(q.respondidos) }}</td><td class="num numero">{{ num(q.pendentes) }}</td>
                    <td class="num"><span class="pill" :class="classeRespostas(q.respostas_pct)">{{ pct(q.respostas_pct) }}</span></td>
                  </template>
                  <td v-if="acompanha" class="fixa"><button v-if="detalhesDe(q)" type="button" class="detalhes" @click="aberto = detalhesDe(q)">Detalhes</button></td>
                </tr>
                <tr v-if="!dados.questionarios.length"><td colspan="12" class="fraco">Nenhum questionário no período.</td></tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
      </section>
    </template>

    <PainelDetalhes v-if="aberto" :questionario="aberto" @fechar="aberto = null" />
  </main>
</template>

<style scoped>
.voltar { display: inline-block; margin-bottom: 12px; font-size: 13px; }
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.filtros { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
.filtros label { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.filtros select { max-width: 320px; }
.bloco { margin-top: 16px; }
.atualizando { opacity: .6; transition: opacity .2s; }
.duas { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); gap: 16px; }
@media (max-width: 1100px) { .duas { grid-template-columns: 1fr; } }
.barra { height: 6px; border-radius: 99px; background: var(--superficie-2); margin-top: 8px; overflow: hidden; }
.barra i { display: block; height: 100%; background: var(--st-ativo); border-radius: 99px; }
.num { text-align: right; }
.barra-tabela { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: center; margin-bottom: 10px; }
.lista { max-height: 70vh; }
.botao-excel { display: inline-block; border: 1px solid #0a7a3b; color: #fff; background: #0a8a3c; border-radius: 8px; padding: 6px 14px; font-size: 14px; font-weight: 600; text-decoration: none; }
.botao-excel:hover { background: #087a34; text-decoration: none; }
.tabela-azul td { font-size: 13px; }
.pill { display: inline-flex; font-size: 12px; font-weight: 700; padding: 2px 9px; border-radius: 99px; white-space: nowrap; }
.pill.ok { background: var(--fundo-e5f5e5); color: var(--texto-087a08); } .pill.at { background: var(--fundo-fff4d6); color: var(--texto-8a5c00); }
.pill.cr { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); } .pill.cz { background: var(--superficie-2); color: var(--texto-2); }
.pill.az { background: var(--apoio-fundo); color: var(--destaque); }
.filtro-unidade { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: -6px 0 10px; font-size: 13px; }
.filtro-unidade button { padding: 2px 8px; font-size: 12px; }
.aviso { font-size: 12px; margin: 0 0 12px; }
td.publico { max-width: 260px; }
.abas { display: flex; gap: 4px; border-bottom: 1px solid var(--borda); margin-bottom: 16px; }
.abas button { border: none; border-bottom: 3px solid transparent; border-radius: 0; background: none; padding: 8px 14px; color: var(--texto-2); }
.abas button.ativa { border-bottom-color: var(--destaque); color: var(--destaque); font-weight: 700; }
/* Com a coluna do botão, menos espaço entre as colunas para caber sem rolar para o lado */
.apertada th, .apertada td { padding-left: 5px; padding-right: 5px; }
table.apertada th { font-size: 11px; white-space: nowrap; vertical-align: middle; }
table.apertada :deep(.fx-btn) { width: 16px; height: 16px; margin-left: 3px; }
/* Se ainda assim faltar espaço, o botão fica preso à direita quando a tabela rola para o lado */
td.fixa { position: sticky; right: 0; background: var(--superficie); }
table.tabela-azul th.fixa { right: 0; z-index: 1; }
.detalhes { padding: 3px 10px; font-size: 12px; }
.so-leitor { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
</style>
