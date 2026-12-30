<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
// Vidas ativas: funcionários de todas as empresas (ou de uma), por situação do SOC, admitidos × inativados e alertas de cadastro.
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, salvarArquivo } from '../api.js'
import AlertaDuplicados from '../components/AlertaDuplicados.vue'
import Autocompletar from '../components/Autocompletar.vue'
import FiltroPeriodo from '../components/FiltroPeriodo.vue'
import GraficoBarras from '../components/GraficoBarras.vue'
import ProgressoRelatorio from '../components/ProgressoRelatorio.vue'
import { dataBr, periodoDaRota } from '../periodo.js'
import { pode, podeDescartarDuplicidade } from '../sessao.js'

const route = useRoute()
const router = useRouter()
const ROTULOS = { Ativo: 'Ativos', Afastado: 'Afastados', 'Férias': 'Férias', Pendente: 'Pendentes', Inativo: 'Inativos' }
const PADRAO = ['Ativo', 'Afastado', 'Férias', 'Pendente']

const periodo = computed(() => periodoDaRota(route.query))
const empresa = computed(() => route.query.empresa || '')
const unidade = computed(() => route.query.unidade || '')
const situacoes = computed(() => (route.query.situacoes ? route.query.situacoes.split(',') : PADRAO))
const empresas = ref([])
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')
const limiteVarias = ref(30)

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
    dados.value = await api.vidas({ ...periodo.value, empresa: empresa.value, unidade: unidade.value, situacoes: situacoes.value })
  } catch (e) {
    erro.value = e.message === 'Erro 404' ? 'Empresa não encontrada ou sem acesso para o seu usuário.' : e.message
  } finally {
    carregando.value = false
  }
}
watch([empresa, unidade, periodo, situacoes], carregar, { immediate: true })

// Relatórios em Excel (só equipe). Com CPF o SOC é consultado empresa a empresa: para todas leva minutos
const baixando = ref('')
const mesCompetencia = ref(new Date().toISOString().slice(0, 7))
const filtroAtual = () => ({ empresa: empresa.value, unidade: unidade.value })
function baixarRelatorio(cpf) {
  return baixarArquivo(cpf ? 'cpf' : 'lista', api.urlVidasExcel({ ...filtroAtual(), situacoes: situacoes.value, cpf }))
}
function baixarCompetencia() {
  return baixarArquivo('competencia', api.urlVidasCompetencia({ mes: mesCompetencia.value, ...filtroAtual() }))
}
async function baixarArquivo(tipo, url) {
  baixando.value = tipo
  erro.value = ''
  try {
    const resposta = await fetch(url, { credentials: 'same-origin' })
    if (!resposta.ok) {
      const corpo = await resposta.json().catch(() => ({}))
      throw new Error(corpo.erro || corpo.detail || `Erro ${resposta.status}`)
    }
    const nome = (resposta.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'vidas_ativas.xlsx'
    salvarArquivo({ arquivo: await resposta.blob(), nome })
  } catch (e) {
    erro.value = e.message
  } finally {
    baixando.value = ''
  }
}

function mudar(campos) {
  router.replace({ query: { ...route.query, ...campos } })
}
function alternarSituacao(s) {
  const atual = new Set(situacoes.value)
  atual.has(s) ? atual.delete(s) : atual.add(s)
  if (!atual.size) return
  const lista = dados.value.situacoes_todas.filter((x) => atual.has(x))
  mudar({ situacoes: lista.join(',') === PADRAO.join(',') ? undefined : lista.join(',') })
}

const ind = computed(() => dados.value?.indicadores)
const num = (v) => (v ?? 0).toLocaleString('pt-BR')
const sinal = (v) => (v > 0 ? `+${num(v)}` : v < 0 ? `−${num(-v)}` : '0')
const porEmpresa = computed(() => dados.value?.agrupamento === 'empresa')
const colunasLinhas = computed(() => [
  { rotulo: porEmpresa.value ? 'Empresa' : 'Unidade', valor: (l) => l.nome },
  ...(porEmpresa.value ? [{ rotulo: 'Tipo', valor: (l) => l.tipo, lista: true }] : []),
  { rotulo: 'Vidas', valor: (l) => l.vidas, tipo: 'num', semBusca: true },
  ...(dados.value?.situacoes_todas || []).map((s) => ({ rotulo: ROTULOS[s], valor: (l) => l[s], tipo: 'num', semBusca: true })),
  { rotulo: 'Admitidos', valor: (l) => l.admitidos, tipo: 'num', semBusca: true },
  { rotulo: 'Inativados', valor: (l) => l.inativados, tipo: 'num', semBusca: true },
  { rotulo: 'Saldo', valor: (l) => l.saldo, tipo: 'num', semBusca: true },
  { rotulo: 'Duplicados', valor: (l) => l.duplicados, tipo: 'num', semBusca: true },
])
const colunasVarias = [
  { rotulo: 'Funcionário', valor: (g) => g.nome },
  { rotulo: 'Cadastros', titulo: 'Cadastros (empresa · código · unidade · cargo · admissão)',
    valor: (g) => g.cadastros.flatMap((c) => [c.empresa, c.codigo, c.unidade, c.cargo]) },
]
const resumoSituacoes = computed(() => situacoes.value.filter((s) => ind.value?.por_situacao[s])
  .map((s) => `${num(ind.value.por_situacao[s])} ${ROTULOS[s].toLowerCase()}`).join(' · '))
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>Vidas ativas</h1>
        <p class="subtitulo">Funcionários {{ empresa ? 'da empresa' : 'de todas as empresas' }}: quem está ativo hoje, quem entrou e quem saiu no período.</p>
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
      Unidade: <b>{{ dados.filtro.unidade.nome }}</b>
      <button type="button" class="fantasma" @click="mudar({ unidade: undefined })">✕ ver a empresa inteira</button>
    </p>
    <ProgressoRelatorio :ativo="!!baixando" :texto="baixando === 'cpf' ? 'Gerando o relatório com CPF (consulta o SOC empresa a empresa)…' : 'Gerando o relatório…'" />
    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !dados" class="fraco">Carregando…</p>

    <template v-if="dados">
      <div class="situacoes" :class="{ atualizando: carregando }">
        <span class="fraco">Situação no SOC:</span>
        <label v-for="s in dados.situacoes_todas" :key="s">
          <input type="checkbox" :checked="situacoes.includes(s)" @change="alternarSituacao(s)" />
          {{ ROTULOS[s] }} <b>{{ num(ind.por_situacao[s]) }}</b>
        </label>
        <span class="fraco dica">Padrão: todas menos inativos. Marque "Inativos" para contar também quem saiu.</span>
        <router-link v-if="dados.pode_descartar" to="/vidas/conciliacao" class="botao-conciliar">Conciliar com a Contabilidade</router-link>
      </div>

      <section v-if="dados.pode_descartar && pode('vidas', 'exportar')" class="cartao relatorios">
        <h2>Relatórios em Excel <span class="fraco">· {{ empresa ? 'empresa escolhida' : 'Todas as empresas' }}{{ unidade ? ', unidade escolhida' : '' }}</span></h2>
        <div class="acoes-rel">
          <button type="button" class="primario" :disabled="!!baixando" title="Aba Resumo (vidas por empresa) + aba Vidas ativas, sem CPF" @click="baixarRelatorio(false)">{{ baixando === 'lista' ? 'Gerando…' : 'Relatório de vidas ativas' }}</button>
          <button type="button" :disabled="!!baixando" title="Igual ao relatório, com CPF (consulta o SOC empresa a empresa, demora)" @click="baixarRelatorio(true)">{{ baixando === 'cpf' ? 'Gerando… (busca CPFs)' : 'Com CPF (demora)' }}</button>
          <span class="competencia">
            <label><span class="fraco">Competência</span><input v-model="mesCompetencia" type="month" /></label>
            <button type="button" class="primario" :disabled="!!baixando || !mesCompetencia" @click="baixarCompetencia">
              {{ baixando === 'competencia' ? 'Gerando…' : 'Documento total da competência' }}</button>
          </span>
        </div>
      </section>

      <section class="grade-kpi" :class="{ atualizando: carregando }">
        <div class="cartao kpi destaque"><div class="rotulo">Vidas nas situações marcadas</div><div class="valor">{{ num(ind.vidas) }}</div>
          <div class="nota">{{ resumoSituacoes }}<template v-if="porEmpresa"> · {{ num(ind.empresas) }} empresas</template></div></div>
        <div class="cartao kpi"><div class="rotulo">Admitidos no período</div><div class="valor verde">{{ sinal(ind.admitidos) }}</div><div class="nota">pela data de admissão</div></div>
        <div class="cartao kpi"><div class="rotulo">Inativados no período</div><div class="valor vermelho">{{ sinal(-ind.inativados) }}</div><div class="nota">pela demissão ou inativação</div></div>
        <div class="cartao kpi"><div class="rotulo">Saldo</div><div class="valor">{{ sinal(ind.saldo) }}</div><div class="nota">admitidos − inativados</div></div>
      </section>

      <div class="duas bloco" :class="{ atualizando: carregando }">
        <section class="cartao">
          <h2>Admitidos × inativados por mês</h2>
          <p class="subtitulo">De {{ dataBr(dados.inicio) }} a {{ dataBr(dados.fim) }}.</p>
          <GraficoBarras :categorias="dados.por_mes.map((m) => m.rotulo)" unidade="funcionários"
                         :series="[{ nome: 'Admitidos', cor: '#00558C', valores: dados.por_mes.map((m) => m.admitidos) },
                                   { nome: 'Inativados', cor: '#e08a8a', valores: dados.por_mes.map((m) => m.inativados) }]" />
        </section>
        <section class="cartao">
          <h2>Alertas de cadastro</h2>
          <table class="alertas">
            <tbody>
              <tr><td>Cadastros duplicados na mesma empresa</td><td class="num"><b>{{ num(dados.alertas.duplicados.length) }}</b></td>
                <td><a href="#duplicados">Ver</a></td></tr>
              <tr v-if="porEmpresa"><td>Mesma pessoa ativa em duas empresas</td><td class="num"><b>{{ num(dados.alertas.varias_empresas.length) }}</b></td>
                <td><a href="#varias">Ver</a></td></tr>
            </tbody>
          </table>
          <p v-if="porEmpresa" class="explica"><b>Mesma pessoa em duas empresas</b> (mesmo nome e data de nascimento): pode ser
            <b>vínculo duplo legítimo</b> (ex.: professor na Educação e na Sede) ou <b>transferência sem inativar</b> o cadastro antigo.
            <template v-if="dados.alertas.pares.length"></template></p>
        </section>
      </div>

      <section class="cartao bloco" :class="{ atualizando: carregando }">
        <h2>Por {{ porEmpresa ? 'empresa' : 'unidade' }}</h2>
        <p class="subtitulo">{{ porEmpresa ? 'Clique na empresa para ver por unidade.' : 'Unidades da empresa escolhida.' }}</p>
        <FiltroTabela :linhas="dados.linhas" :colunas="colunasLinhas" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem">
            <table class="tabela-azul">
              <thead><tr><th>{{ porEmpresa ? 'Empresa' : 'Unidade' }}</th><th v-if="porEmpresa">Tipo</th><th class="num">Vidas</th>
                <th v-for="s in dados.situacoes_todas" :key="s" class="num">{{ ROTULOS[s] }}</th>
                <th class="num">Admitidos</th><th class="num">Inativados</th><th class="num">Saldo</th><th class="num">Duplicados</th></tr></thead>
              <tbody>
                <tr v-for="l in visiveis" :key="l.codigo">
                  <td><a v-if="porEmpresa" href="#" @click.prevent="mudar({ empresa: l.codigo })">{{ l.nome }}</a>
                    <a v-else-if="l.codigo" href="#" @click.prevent="mudar({ unidade: l.codigo })">{{ l.nome }}</a><template v-else>{{ l.nome }}</template></td>
                  <td v-if="porEmpresa">{{ l.tipo }}</td>
                  <td class="num numero forte">{{ num(l.vidas) }}</td>
                  <td v-for="s in dados.situacoes_todas" :key="s" class="num numero" :class="{ fraco: !situacoes.includes(s) }">{{ num(l[s]) }}</td>
                  <td class="num numero">+{{ num(l.admitidos) }}</td><td class="num numero">−{{ num(l.inativados) }}</td>
                  <td class="num numero">{{ sinal(l.saldo) }}</td>
                  <td class="num"><span v-if="l.duplicados" class="pill">{{ num(l.duplicados) }}</span><span v-else class="fraco">—</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
      </section>

      <AlertaDuplicados v-if="dados.alertas.duplicados.length" id="duplicados" class="bloco" :grupos="dados.alertas.duplicados"
                        :pode-descartar="dados.pode_descartar && podeDescartarDuplicidade()" :mostrar-empresa="porEmpresa"
                        :mostrar-convocacao="dados.mostra_convocacao" @descartado="carregar" />

      <section v-if="porEmpresa && dados.alertas.varias_empresas.length" id="varias" class="cartao bloco">
        <h2>Mesma pessoa ativa em duas empresas</h2>
        <p class="subtitulo">{{ num(dados.alertas.varias_empresas.length) }} pessoas. Pode ser vínculo duplo legítimo ou transferência sem inativar o cadastro antigo.</p>
        <details>
          <summary>Ver a lista</summary>
          <FiltroTabela :linhas="dados.alertas.varias_empresas" :colunas="colunasVarias" v-slot="{ linhas: visiveis }">
            <div class="tabela-rolagem">
              <table>
                <thead><tr><th>Funcionário</th><th>Cadastros (empresa · código · unidade · cargo · admissão)</th></tr></thead>
                <tbody>
                  <tr v-for="g in visiveis.slice(0, limiteVarias)" :key="g.nome + g.nascimento">
                    <td><b>{{ g.nome }}</b><span class="fraco detalhe">nasc. {{ g.nascimento }}</span></td>
                    <td><div v-for="c in g.cadastros" :key="c.empresa + c.codigo">{{ c.empresa }} · {{ c.codigo }} · {{ c.unidade }} · {{ c.cargo }} · {{ dataBr(c.admissao) }}<span v-if="c.situacao !== 'Ativo'" class="fraco"> ({{ c.situacao }})</span></div></td>
                  </tr>
                </tbody>
              </table>
            </div>
            <button v-if="visiveis.length > limiteVarias" type="button" class="secundario mais" @click="limiteVarias += 30">Mostrar mais</button>
          </FiltroTabela>
        </details>
      </section>
    </template>
  </main>
</template>

<style scoped>
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.filtros { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
.filtros label { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.filtros select { max-width: 320px; }
.situacoes { display: flex; gap: 16px; flex-wrap: wrap; align-items: center; font-size: 13px; padding: 9px 12px; border: 1px solid var(--grade); border-radius: 10px; background: var(--superficie-2); margin-bottom: 14px; }
.situacoes label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
.situacoes input { padding: 0; }
.dica { font-size: 12px; }
.relatorios { margin-bottom: 14px; }
.acoes-rel { display: flex; gap: 10px; flex-wrap: wrap; align-items: flex-end; margin-top: 10px; }
.competencia { display: inline-flex; gap: 8px; align-items: flex-end; margin-left: auto; }
.competencia label { display: flex; flex-direction: column; gap: 3px; font-size: 13px; }
.botao-conciliar { margin-left: auto; font-weight: 700; color: var(--destaque); }
.filtro-unidade { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: -6px 0 14px; font-size: 13px; }
.filtro-unidade button { padding: 2px 8px; font-size: 12px; }
.bloco { margin-top: 16px; }
.atualizando { opacity: .6; transition: opacity .2s; }
.kpi.destaque { background: var(--marca); border-color: var(--destaque); }
.kpi.destaque .rotulo, .kpi.destaque .nota { color: rgba(255, 255, 255, .85); }
.kpi.destaque .valor { color: #fff; }
.valor.verde { color: var(--texto-087a08); } .valor.vermelho { color: var(--st-ocioso); }
.duas { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; }
@media (max-width: 1100px) { .duas { grid-template-columns: 1fr; } }
table.alertas td { padding: 8px 6px; }
.explica { background: var(--superficie-2); border-radius: 10px; padding: 9px 12px; font-size: 12.8px; color: var(--texto-2); margin: 10px 0 0; }
.explica b { color: var(--texto); }
.num { text-align: right; }
td.forte { font-weight: 700; }
td.fraco { color: var(--texto-fraco); }
.pill { display: inline-block; background: var(--fundo-efe7fb); color: var(--texto-5b2fa6); font-weight: 700; font-size: 12px; border-radius: 99px; padding: 1px 9px; }
summary { cursor: pointer; font-weight: 700; color: var(--destaque); padding: 4px 0; }
.detalhe { display: block; font-size: 12px; }
.mais { margin-top: 10px; }
.tabela-rolagem { max-height: 70vh; }
</style>
