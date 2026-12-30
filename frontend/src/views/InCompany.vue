<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import Autocompletar from '../components/Autocompletar.vue'
import { dataBr } from '../periodo.js'
import { pode } from '../sessao.js'

// Exames in company (só a equipe). Em vez de a pessoa ir à clínica, a clínica vai até a unidade e atende quem tem
// só o exame clínico pendente (sem complementar). O SOC não registra isso: a enfermeira marca o atendimento aqui
// (unidade, data, clínica) e o relatório cruza a data com as fichas criadas no SOC.
// A tela inteira filtra por empresa e unidade (barra do topo); cada parte tem seus próprios períodos.
const route = useRoute()
const router = useRouter()

const empresa = computed(() => route.query.empresa || '')
const unidade = computed(() => route.query.unidade || '')
const inicio = computed(() => route.query.inicio || '') // vencimentos (passo 1)
const fim = computed(() => route.query.fim || '')
const periodoEscolhido = computed(() => !!(inicio.value && fim.value))
const n = (v) => (v ?? 0).toLocaleString('pt-BR')

// Abas na ordem do trabalho: ver o que vence, marcar/acompanhar, relatórios
const ABAS = [
  ['pendentes', 'Exames pendentes', 'Quem vence no período'],
  ['atendimentos', 'Atendimentos marcados', 'Datas, clínicas e sincronização'],
  ['painel', 'Painel e relatórios', 'Totais por clínica e PDFs'],
]
const aba = computed(() => (ABAS.some((a) => a[0] === route.query.aba) ? route.query.aba : 'pendentes'))

const empresas = ref([])
const prestadores = ref([])
const unidadesDaEmpresa = ref([])
const erro = ref('')

onMounted(async () => {
  try {
    const [lista, clinicas] = await Promise.all([api.empresas(), api.prestadores()])
    empresas.value = lista.empresas
    prestadores.value = clinicas.prestadores
  } catch (e) {
    erro.value = e.message
  }
})

function mudar(campos) {
  router.replace({ query: { ...route.query, ...campos } })
}

// Unidades da empresa escolhida (para o filtro do topo)
watch(empresa, async (codigo) => {
  unidadesDaEmpresa.value = []
  if (!codigo) return
  try {
    unidadesDaEmpresa.value = (await api.unidadesInCompany(codigo)).unidades
  } catch (e) {
    erro.value = e.message
  }
}, { immediate: true })

const opcoesPrestador = computed(() => prestadores.value.map((p) => ({ valor: p.codigo, rotulo: p.cidade ? `${p.nome} · ${p.cidade}/${p.uf}` : p.nome })))

// ---------------------------------------------------------------- PDFs
const baixando = ref('')
const erroPdf = ref('')
async function pdf(tipo, filtros, chave) {
  baixando.value = chave
  erroPdf.value = ''
  try {
    const { arquivo, nome } = await api.pdfInCompany(tipo, filtros)
    const link = document.createElement('a')
    link.href = URL.createObjectURL(arquivo)
    link.download = nome
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 10000)
  } catch (e) {
    erroPdf.value = e.message
  } finally {
    baixando.value = ''
  }
}

// ---------------------------------------------------------------- Painel geral e atendimentos marcados (mesmos filtros)
const clinica = ref('')
const adeDe = ref('') // datas dos atendimentos
const adeAte = ref('')
const conteudo = ref('ambos') // o que o relatório traz
const CONTEUDOS = [['realizados', 'Realizados'], ['pendentes', 'Pendentes'], ['ambos', 'Os dois']]
const painel = ref(null)
const atendimentos = ref([])
const erroAtend = ref('')
const filtrosAtend = () => ({ empresa: empresa.value, unidade: unidade.value, prestador: clinica.value, inicio: adeDe.value, fim: adeAte.value })

async function carregarAtendimentos() {
  erroAtend.value = ''
  try {
    const [p, a] = await Promise.all([api.painelInCompany(filtrosAtend()), api.atendimentosInCompany(filtrosAtend())])
    painel.value = p
    atendimentos.value = a.atendimentos
  } catch (e) {
    erroAtend.value = e.message
  }
}
watch([empresa, unidade, clinica, adeDe, adeAte], carregarAtendimentos, { immediate: true })

const periodoAtend = computed(() => !!(adeDe.value && adeAte.value))
const relatorioDaClinica = (c) => pdf('relatorio', { ...filtrosAtend(), prestador: c.codigo || c.clinica, conteudo: conteudo.value }, `c${c.clinica}`)
const relatorioGeral = () => pdf('relatorio', { ...filtrosAtend(), prestador: clinica.value, conteudo: conteudo.value }, 'geral')
const relatorioDoAtendimento = (a) => pdf('relatorio', { atendimento: a.id, conteudo: conteudo.value }, `r${a.id}`)

const sincronizando = ref('') // 'todos' ou o id do atendimento
const avisoSinc = ref('')
async function sincronizar(a) {
  sincronizando.value = a ? String(a.id) : 'todos'
  erroAtend.value = avisoSinc.value = ''
  try {
    const r = await api.sincronizarInCompany(a ? { atendimento: a.id } : filtrosAtend())
    avisoSinc.value = `${r.sincronizados.length} atendimento(s) sincronizado(s) com o SOC.`
    if (r.erros.length) erroAtend.value = r.erros.map((x) => `${x.unidade} ${dataBr(x.data)}: ${x.erro}`).join(' | ')
    await carregarAtendimentos()
  } catch (e) {
    erroAtend.value = e.message
  } finally {
    sincronizando.value = ''
  }
}

async function cancelar(a) {
  if (!window.confirm(`Cancelar o atendimento de ${a.unidade_nome} em ${dataBr(a.data)} (${a.prestador})?`)) return
  try {
    await api.cancelarInCompany(a.id)
    await carregarAtendimentos()
  } catch (e) {
    erroAtend.value = e.message
  }
}

// ---------------------------------------------------------------- Passo 1: exames pendentes por empresa e unidade
const dados = ref(null)
const carregando = ref(false)
const aberta = ref({})
const selecao = ref({ empresa: '', unidades: [] }) // várias unidades de uma empresa só

async function carregar() {
  dados.value = null
  selecao.value = { empresa: '', unidades: [] }
  erro.value = ''
  if (!periodoEscolhido.value) return
  carregando.value = true
  try {
    dados.value = await api.inCompany({ empresa: empresa.value, unidade: unidade.value, inicio: inicio.value, fim: fim.value })
    aberta.value = empresa.value ? { [empresa.value]: true } : {}
  } catch (e) {
    erro.value = e.message === 'Erro 404' ? 'Empresa não encontrada ou sem acesso para o seu usuário.' : e.message
  } finally {
    carregando.value = false
  }
}
watch([empresa, unidade, inicio, fim], carregar, { immediate: true })

const comComplementar = (x) => x.clinicos - x.so_clinico
const pct = (x) => (x.clinicos ? Math.round(x.so_clinico / x.clinicos * 100) : 0)

function alternar(e, u) {
  const s = selecao.value
  if (s.empresa !== e.codigo) { selecao.value = { empresa: e.codigo, unidades: [u.codigo] }; return }
  s.unidades = s.unidades.includes(u.codigo) ? s.unidades.filter((c) => c !== u.codigo) : [...s.unidades, u.codigo]
}
const marcada = (e, u) => selecao.value.empresa === e.codigo && selecao.value.unidades.includes(u.codigo)
// Filtro das unidades pendentes: filtra unidade por unidade e depois junta de novo por empresa
const unidadesPendentes = computed(() => (dados.value?.empresas || []).flatMap((e) => e.unidades.map((u) => ({ e, u }))))
const COLUNAS_PENDENTES = [
  { rotulo: 'Empresa / unidade', valor: (l) => [l.e.nome, l.u.nome, ...l.u.clinicas] },
  { rotulo: 'Exames clínicos', valor: (l) => l.u.clinicos, tipo: 'num', semBusca: true },
  { rotulo: 'Atendíveis (só clínico)', valor: (l) => l.u.so_clinico, tipo: 'num', semBusca: true },
  { rotulo: 'Com complementar', valor: (l) => comComplementar(l.u), tipo: 'num', semBusca: true },
]
function porEmpresa(visiveis) {
  const grupos = new Map()
  for (const { e, u } of visiveis) {
    if (!grupos.has(e.codigo)) grupos.set(e.codigo, { ...e, unidades: [] })
    grupos.get(e.codigo).unidades.push(u)
  }
  return [...grupos.values()].map((g) => ({ ...g, clinicos: g.unidades.reduce((s, u) => s + u.clinicos, 0), so_clinico: g.unidades.reduce((s, u) => s + u.so_clinico, 0) }))
}
const COLUNAS_ATENDIMENTOS = [
  { rotulo: 'Data', valor: (a) => a.data, tipo: 'data' },
  { rotulo: 'Empresa', valor: (a) => a.empresa_nome },
  { rotulo: 'Unidade', valor: (a) => a.unidade_nome },
  { rotulo: 'Clínica', valor: (a) => a.prestador },
  { rotulo: 'Atendíveis', valor: (a) => a.atendiveis, tipo: 'num', semBusca: true },
  { rotulo: 'Atendidos', valor: (a) => (a.situacao === 'Realizado' ? a.atendidos : null), tipo: 'num', semBusca: true },
  { rotulo: 'Ficha sem exame', valor: (a) => (a.situacao === 'Realizado' ? a.sem_exame : null), tipo: 'num', semBusca: true },
  { rotulo: 'Situação', valor: (a) => a.situacao, lista: true },
]
const COLUNAS_CLINICAS = [
  { rotulo: 'Clínica', valor: (c) => c.clinica },
  { rotulo: 'Atendimentos', valor: (c) => c.atendimentos, tipo: 'num', semBusca: true },
  { rotulo: 'Unidades', valor: (c) => c.unidades, tipo: 'num', semBusca: true },
  { rotulo: 'Atendidos', valor: (c) => c.atendidos, tipo: 'num', semBusca: true },
  { rotulo: 'Ficha sem exame', valor: (c) => c.sem_exame, tipo: 'num', semBusca: true },
  { rotulo: 'Ainda pendentes', valor: (c) => c.pendentes, tipo: 'num', semBusca: true },
]
const empresaDaSelecao = computed(() => dados.value?.empresas.find((e) => e.codigo === selecao.value.empresa))
const unidadesDaSelecao = computed(() => (empresaDaSelecao.value?.unidades || []).filter((u) => selecao.value.unidades.includes(u.codigo)))
const atendiveisDaSelecao = computed(() => unidadesDaSelecao.value.reduce((s, u) => s + u.so_clinico, 0))

const listaDe = (codigoEmpresa, codigos, chave) => pdf('lista', { empresa: codigoEmpresa, unidades: codigos.join(','), inicio: inicio.value, fim: fim.value }, chave)

// ---------------------------------------------------------------- Passo 2: marcar atendimento
const formVazio = () => ({ empresa: '', unidades: [], data: '', prestador_codigo: '', prestador_nome: '', foraDaLista: false, observacao: '' })
const marcando = ref(null)
const unidadesDoForm = ref([])
const buscaUnidade = ref(0) // remonta a busca depois de cada escolha, para o campo voltar vazio
const salvando = ref(false)
const erroForm = ref('')

async function carregarUnidadesDoForm(codigo) {
  unidadesDoForm.value = []
  if (!codigo) return
  try {
    unidadesDoForm.value = (await api.unidadesInCompany(codigo, inicio.value, fim.value)).unidades
  } catch (e) {
    erroForm.value = e.message
  }
}
async function abrirMarcar(codigoEmpresa = '', unidades = []) {
  marcando.value = { ...formVazio(), empresa: codigoEmpresa, unidades: [...unidades] }
  erroForm.value = ''
  await carregarUnidadesDoForm(codigoEmpresa)
}
const novoAtendimento = () => abrirMarcar(empresa.value, unidade.value ? [unidade.value] : [])
const marcarSelecao = () => abrirMarcar(selecao.value.empresa, selecao.value.unidades)
async function trocarEmpresaDoForm(codigo) {
  marcando.value.empresa = codigo
  marcando.value.unidades = []
  await carregarUnidadesDoForm(codigo)
}
const opcoesUnidadeForm = computed(() => unidadesDoForm.value.filter((u) => !marcando.value?.unidades.includes(u.codigo))
  .map((u) => ({ valor: u.codigo, rotulo: `${u.nome} · ${u.so_clinico} atendíveis` })))
const unidadeForm = (codigo) => unidadesDoForm.value.find((u) => u.codigo === codigo)
function adicionarUnidade(codigo) {
  if (!codigo) return
  marcando.value.unidades.push(codigo)
  buscaUnidade.value++
}
const adicionarTodas = () => {
  marcando.value.unidades = unidadesDoForm.value.filter((u) => u.so_clinico).map((u) => u.codigo)
}
const atendiveisDoForm = computed(() => (marcando.value?.unidades || []).reduce((s, c) => s + (unidadeForm(c)?.so_clinico || 0), 0))

async function salvar() {
  const f = marcando.value
  salvando.value = true
  erroForm.value = ''
  try {
    await api.marcarInCompany({ empresa: f.empresa, unidades: f.unidades, data: f.data, observacao: f.observacao,
      prestador_codigo: f.foraDaLista ? '' : f.prestador_codigo, prestador_nome: f.foraDaLista ? f.prestador_nome : '' })
    marcando.value = null
    mudar({ aba: 'atendimentos' })
    await carregarAtendimentos()
  } catch (e) {
    erroForm.value = e.message
  } finally {
    salvando.value = false
  }
}
</script>

<template>
  <main class="pagina">
    <div class="cabecalho barra">
      <div>
        <h1>Exames in company</h1>
        <p class="subtitulo">
          A clínica vai até a unidade e atende quem tem <b>só o exame clínico</b> pendente. Siga as etapas abaixo:
          veja os pendentes, marque o atendimento (data e clínica) e acompanhe nos relatórios.
        </p>
      </div>
      <button v-if="pode('in_company', 'inclusao')" type="button" class="primario" @click="novoAtendimento">+ Novo atendimento in company</button>
    </div>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>

    <!-- Filtro de toda a tela -->
    <section class="cartao">
      <div class="filtros">
        <label>
          <span class="fraco">Empresa</span>
          <Autocompletar :model-value="empresa" :opcoes="empresas" vazio="Todas" rotulo="Empresa"
            @update:model-value="v => mudar({ empresa: v || undefined, unidade: undefined })" />
        </label>
        <label>
          <span class="fraco">Unidade</span>
          <Autocompletar :model-value="unidade" :opcoes="unidadesDaEmpresa" :desabilitado="!empresa"
            :vazio="empresa ? 'Todas as unidades' : 'Escolha a empresa'" rotulo="Unidade"
            @update:model-value="v => mudar({ unidade: v || undefined })" />
        </label>
        <span class="fraco dica">Vale para as três etapas.</span>
      </div>
    </section>

    <!-- Abas, na ordem do trabalho -->
    <nav class="abas" role="tablist" aria-label="Etapas dos exames in company">
      <button v-for="[chave, rotulo, dica] in ABAS" :key="chave" type="button" role="tab" :class="{ ativa: aba === chave }"
              :aria-selected="aba === chave" @click="mudar({ aba: chave === 'pendentes' ? undefined : chave })">
        <span class="passo">{{ ABAS.findIndex((a) => a[0] === chave) + 1 }}</span>
        <span class="aba-texto"><b>{{ rotulo }}</b><small>{{ dica }}</small></span>
      </button>
    </nav>

    <!-- Período e clínica dos atendimentos: valem para as abas 2 e 3 -->
    <section v-if="aba !== 'pendentes'" class="cartao bloco">
      <div class="filtros">
        <label class="periodo"><span class="fraco">Atendimentos de</span><input type="date" v-model="adeDe" :max="adeAte || undefined" aria-label="Atendimentos a partir de" /></label>
        <label class="periodo"><span class="fraco">até</span><input type="date" v-model="adeAte" :min="adeDe || undefined" aria-label="Atendimentos até" /></label>
        <label><span class="fraco">Clínica</span>
          <Autocompletar v-model="clinica" :opcoes="opcoesPrestador" vazio="Todas as clínicas" rotulo="Clínica" /></label>
        <span class="fraco dica">Sem datas, entram todos os atendimentos marcados.</span>
      </div>
      <p v-if="erroAtend" class="erro" role="alert">{{ erroAtend }}</p>
    </section>

    <!-- 1. Exames pendentes -->
    <section v-if="aba === 'pendentes'" class="cartao bloco">
      <div class="barra">
        <div>
          <h2>Exames pendentes</h2>
          <p class="subtitulo">Exames clínicos cujo "refazer em" cai no período. Marque as unidades e clique em "Marcar atendimento".</p>
        </div>
      </div>
      <div class="filtros">
        <label class="periodo"><span class="fraco">Vencimentos de</span>
          <input type="date" :value="inicio" :max="fim || undefined" @change="mudar({ inicio: $event.target.value || undefined })" aria-label="Vencimentos a partir de" /></label>
        <label class="periodo"><span class="fraco">até</span>
          <input type="date" :value="fim" :min="inicio || undefined" @change="mudar({ fim: $event.target.value || undefined })" aria-label="Vencimentos até" /></label>
      </div>

      <p v-if="!periodoEscolhido" class="vazio">Escolha o período dos vencimentos (de e até) para ver as unidades e os exames clínicos pendentes.</p>
      <p v-else-if="carregando && !dados" class="fraco">Carregando…</p>

      <template v-if="dados">
        <div class="grade-kpi" :class="{ atualizando: carregando }">
          <div class="cartao kpi destaque"><div class="rotulo">Exames clínicos a vencer no período</div><div class="valor">{{ n(dados.totais.clinicos) }}</div>
            <div class="nota">{{ dataBr(dados.inicio) }} a {{ dataBr(dados.fim) }}</div></div>
          <div class="cartao kpi"><div class="rotulo">Podem ser atendidos in company</div>
            <div class="valor">{{ n(dados.totais.so_clinico) }} <small v-if="dados.totais.clinicos">· {{ pct(dados.totais) }}%</small></div>
            <div class="nota">só o clínico pendente</div></div>
          <div class="cartao kpi"><div class="rotulo">Precisam ir à clínica</div><div class="valor">{{ n(comComplementar(dados.totais)) }}</div>
            <div class="nota">têm exame complementar pendente</div></div>
          <div class="cartao kpi"><div class="rotulo">Unidades</div><div class="valor">{{ n(dados.totais.unidades) }}</div>
            <div class="nota">com exame clínico no período</div></div>
        </div>

        <div v-if="selecao.unidades.length" class="selecao">
          <span><b>{{ selecao.unidades.length }} unidade(s) marcada(s)</b> · {{ n(atendiveisDaSelecao) }} funcionários atendíveis · {{ empresaDaSelecao?.nome }}</span>
          <span class="acoes-linha">
            <button v-if="pode('in_company', 'exportar')" type="button" class="secundario" :disabled="!atendiveisDaSelecao || baixando === 'lista-sel'"
                    @click="listaDe(selecao.empresa, selecao.unidades, 'lista-sel')">{{ baixando === 'lista-sel' ? 'Gerando…' : 'Baixar lista de quem atender (PDF)' }}</button>
            <button v-if="pode('in_company', 'inclusao')" type="button" class="primario" @click="marcarSelecao">Marcar atendimento ({{ selecao.unidades.length }} unidade(s))</button>
          </span>
        </div>

        <p v-if="!dados.empresas.length" class="vazio">Nenhuma unidade com exame clínico pendente neste período.</p>
        <FiltroTabela v-else :linhas="unidadesPendentes" :colunas="COLUNAS_PENDENTES" v-slot="{ linhas: visiveis, filtrando }">
          <div class="tabela-rolagem alta">
            <table class="tabela-azul">
              <thead><tr><th style="width:30px"></th><th>Empresa / unidade</th><th class="num">Exames clínicos</th><th class="num">Atendíveis (só clínico)</th><th class="num">Com complementar</th><th></th></tr></thead>
              <tbody>
                <template v-for="e in porEmpresa(visiveis)" :key="e.codigo">
                  <tr class="empresa" @click="aberta[e.codigo] = !aberta[e.codigo]">
                    <td></td>
                    <td class="forte"><span class="seta" aria-hidden="true">{{ aberta[e.codigo] || filtrando ? '▾' : '▸' }}</span> {{ e.nome }}
                      <span class="fraco">· {{ e.unidades.length }} unidade(s)</span></td>
                    <td class="num forte">{{ n(e.clinicos) }}</td><td class="num forte">{{ n(e.so_clinico) }}</td><td class="num">{{ n(comComplementar(e)) }}</td><td></td>
                  </tr>
                  <tr v-for="u in (aberta[e.codigo] || filtrando ? e.unidades : [])" :key="e.codigo + u.codigo" class="unidade">
                    <td><input type="checkbox" :checked="marcada(e, u)" :aria-label="`Marcar ${u.nome}`" @change="alternar(e, u)" /></td>
                    <td class="recuo">{{ u.nome }}</td>
                    <td class="num">{{ n(u.clinicos) }}</td><td class="num">{{ n(u.so_clinico) }}</td><td class="num">{{ n(comComplementar(u)) }}</td>
                    <td class="acoes-linha">
                      <button v-if="pode('in_company', 'exportar')" type="button" class="secundario" :disabled="!u.so_clinico || baixando === `l${e.codigo}/${u.codigo}`"
                              @click="listaDe(e.codigo, [u.codigo], `l${e.codigo}/${u.codigo}`)">{{ baixando === `l${e.codigo}/${u.codigo}` ? 'Gerando…' : 'Lista (PDF)' }}</button>
                      <button v-if="pode('in_company', 'inclusao')" type="button" class="primario" @click="abrirMarcar(e.codigo, [u.codigo])">Marcar</button>
                    </td>
                  </tr>
                </template>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
        <p class="nota">"Lista (PDF)" = quem a clínica atende na unidade (só clínico, com nome, CPF, cargo e setor). "Marcar" registra a data e a clínica, para o relatório.</p>
      </template>
    </section>

    <!-- 3. Atendimentos marcados -->
    <section v-if="aba === 'atendimentos'" class="cartao bloco">
      <h2>Atendimentos marcados</h2>
      <p class="subtitulo">Usa a empresa, a unidade, a clínica e as datas escolhidas acima. "Atendidos" = exame realizado em ficha criada no SOC na data do atendimento.</p>
      <p v-if="atendimentos.length && pode('in_company', 'inclusao')" class="acoes-linha">
        <button type="button" class="secundario" :disabled="!!sincronizando" @click="sincronizar(null)">
          {{ sincronizando === 'todos' ? 'Sincronizando com o SOC…' : 'Sincronizar todos com o SOC' }}
        </button>
        <span v-if="avisoSinc" class="fraco">{{ avisoSinc }}</span>
      </p>
      <p v-if="!atendimentos.length" class="vazio">Nenhum atendimento in company marcado{{ clinica || adeDe || adeAte || empresa ? ' para esses filtros' : '' }}.</p>
      <FiltroTabela v-else :linhas="atendimentos" :colunas="COLUNAS_ATENDIMENTOS" v-slot="{ linhas: visiveis }">
        <div class="tabela-rolagem alta">
          <table class="tabela-azul">
            <thead><tr><th>Data</th><th>Empresa</th><th>Unidade</th><th>Clínica</th><th class="num">Atendíveis</th><th class="num">Atendidos</th><th class="num">Ficha sem exame</th><th>Situação</th><th></th></tr></thead>
            <tbody>
              <tr v-for="a in visiveis" :key="a.id">
                <td class="numero forte">{{ dataBr(a.data) }}</td>
                <td>{{ a.empresa_nome }}</td>
                <td>{{ a.unidade_nome }}<span v-if="a.observacao" class="fraco obs"> · {{ a.observacao }}</span></td>
                <td>{{ a.prestador }}</td>
                <td class="num">{{ n(a.atendiveis) }}</td>
                <td class="num">{{ a.situacao === 'Realizado' ? n(a.atendidos) : '—' }}</td>
                <td class="num">{{ a.situacao === 'Realizado' ? n(a.sem_exame) : '—' }}</td>
                <td>
                  <span class="selo" :class="a.situacao === 'Realizado' ? 'feito' : ''">{{ a.situacao }}</span>
                  <span v-if="a.situacao === 'Realizado'" class="fraco obs" :title="a.sincronizado_em ? `Última leitura do SOC: ${new Date(a.sincronizado_em).toLocaleString('pt-BR')}` : 'Ainda não lido do SOC'">
                    · SOC {{ a.sincronizacoes }}/2{{ a.dados_atualizados ? '' : ' ⚠' }}
                  </span>
                </td>
                <td class="acoes-linha">
                  <button v-if="a.situacao === 'Realizado' && pode('in_company', 'inclusao')" type="button" class="secundario" :disabled="!!sincronizando" @click="sincronizar(a)">
                    {{ sincronizando === String(a.id) ? 'Sincronizando…' : 'Sincronizar' }}
                  </button>
                  <button v-if="pode('in_company', 'exportar')" type="button" class="secundario" :disabled="baixando === `a${a.id}`" @click="pdf('lista', { atendimento: a.id }, `a${a.id}`)">Lista</button>
                  <button v-if="pode('in_company', 'exportar')" type="button" class="secundario" :disabled="baixando === `r${a.id}`" @click="relatorioDoAtendimento(a)">Relatório</button>
                  <button v-if="pode('in_company', 'exclusao')" type="button" class="fantasma" @click="cancelar(a)">Cancelar</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </FiltroTabela>
      <p class="nota">O relatório segue a opção "O relatório traz" da aba Painel e relatórios. Se a clínica lançar a ficha em outra data, ela não entra em "Atendidos".</p>
    </section>

    <!-- Painel geral -->
    <section v-if="aba === 'painel'" class="cartao bloco">
      <div class="barra">
        <div>
          <h2>Painel e relatórios</h2>
          <p class="subtitulo">Resumo de todos os atendimentos marcados, com a empresa, a unidade, as datas e a clínica escolhidas acima.</p>
        </div>
      </div>
      <template v-if="painel">
        <div class="grade-kpi">
          <div class="cartao kpi destaque"><div class="rotulo">Atendimentos marcados</div><div class="valor">{{ n(painel.totais.marcados) }}</div>
            <div class="nota">em {{ n(painel.totais.unidades) }} unidade(s) de {{ n(painel.totais.empresas) }} empresa(s)</div></div>
          <div class="cartao kpi"><div class="rotulo">Já realizados</div><div class="valor">{{ n(painel.totais.realizados) }}</div>
            <div class="nota">a data já passou · {{ n(painel.totais.marcados - painel.totais.realizados) }} ainda por vir</div></div>
          <div class="cartao kpi"><div class="rotulo">Funcionários atendidos</div><div class="valor">{{ n(painel.totais.atendidos) }}</div>
            <div class="nota">exame realizado nas datas marcadas</div></div>
          <div class="cartao kpi"><div class="rotulo">Clínicas</div><div class="valor">{{ n(painel.totais.clinicas) }}</div>
            <div class="nota">com atendimento marcado</div></div>
        </div>
        <div class="barra conteudo">
          <span class="fraco">O relatório traz:</span>
          <div class="segmento" role="group" aria-label="Conteúdo do relatório">
            <button v-for="[chave, rotulo] in CONTEUDOS" :key="chave" type="button" :class="{ ativo: conteudo === chave }"
                    :aria-pressed="conteudo === chave" @click="conteudo = chave">{{ rotulo }}</button>
          </div>
          <button v-if="pode('in_company', 'exportar')" type="button" class="secundario" :disabled="!painel.totais.marcados || baixando === 'geral'" @click="relatorioGeral">
            {{ baixando === 'geral' ? 'Gerando…' : 'Relatório geral (PDF)' }}</button>
          <span v-if="pode('in_company', 'exportar')" class="fraco">Sem datas, o relatório traz todos os atendimentos dos filtros.</span>
        </div>
        <p v-if="erroPdf" class="erro" role="alert">{{ erroPdf }}</p>
        <p v-if="!painel.clinicas.length" class="vazio">Nenhum atendimento in company marcado{{ clinica || adeDe || adeAte || empresa ? ' para esses filtros' : '' }}.</p>
        <FiltroTabela v-else :linhas="painel.clinicas" :colunas="COLUNAS_CLINICAS" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem">
            <table class="tabela-azul">
              <thead><tr><th>Clínica</th><th class="num">Atendimentos</th><th class="num">Unidades</th><th class="num">Atendidos</th><th class="num">Ficha sem exame</th><th class="num">Ainda pendentes</th><th></th></tr></thead>
              <tbody>
                <tr v-for="c in visiveis" :key="c.clinica">
                  <td class="forte">{{ c.clinica }}</td>
                  <td class="num">{{ n(c.atendimentos) }}</td><td class="num">{{ n(c.unidades) }}</td>
                  <td class="num">{{ n(c.atendidos) }}</td><td class="num">{{ n(c.sem_exame) }}</td><td class="num">{{ n(c.pendentes) }}</td>
                  <td class="acoes-linha"><button v-if="pode('in_company', 'exportar')" type="button" class="secundario" :disabled="baixando === `c${c.clinica}`" @click="relatorioDaClinica(c)">
                    {{ baixando === `c${c.clinica}` ? 'Gerando…' : 'Relatório da clínica (PDF)' }}</button></td>
                </tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
      </template>
    </section>

    <!-- Marcar atendimento -->
    <div v-if="marcando" class="fundo" @click.self="marcando = null">
      <form class="cartao janela" role="dialog" aria-label="Marcar atendimento in company" @submit.prevent="salvar">
        <h2>Novo atendimento in company</h2>
        <label>Empresa
          <Autocompletar :model-value="marcando.empresa" :opcoes="empresas" vazio="Escolha a empresa" rotulo="Empresa" @update:model-value="trocarEmpresaDoForm" />
        </label>
        <label>Unidades (uma ou mais)
          <Autocompletar :key="buscaUnidade" model-value="" :opcoes="opcoesUnidadeForm" :desabilitado="!marcando.empresa"
            :vazio="marcando.empresa ? 'Buscar unidade para adicionar' : 'Escolha a empresa primeiro'" rotulo="Unidade" @update:model-value="adicionarUnidade" />
        </label>
        <div v-if="marcando.unidades.length" class="chips-area">
          <span v-for="c in marcando.unidades" :key="c" class="chip">{{ unidadeForm(c)?.nome || c }}
            <b>{{ unidadeForm(c)?.so_clinico ?? '' }} atendíveis</b>
            <i role="button" tabindex="0" :aria-label="`Tirar ${unidadeForm(c)?.nome || c}`" @click="marcando.unidades = marcando.unidades.filter((x) => x !== c)">×</i></span>
          <p class="nota">{{ marcando.unidades.length }} unidade(s) · {{ n(atendiveisDoForm) }} atendíveis</p>
        </div>
        <button v-if="marcando.empresa" type="button" class="fantasma esq" @click="adicionarTodas">Adicionar todas as unidades com atendíveis</button>
        <div class="duas-colunas">
          <label>Data do atendimento <input type="date" v-model="marcando.data" required /></label>
          <label>Clínica (prestador)
            <Autocompletar v-if="!marcando.foraDaLista" v-model="marcando.prestador_codigo" :opcoes="opcoesPrestador" vazio="Buscar clínica do SOC" rotulo="Clínica" />
            <input v-else v-model="marcando.prestador_nome" type="text" maxlength="255" placeholder="Nome da clínica" />
          </label>
        </div>
        <label class="marca"><input type="checkbox" v-model="marcando.foraDaLista" /> A clínica não está na lista do SOC</label>
        <label>Observação <input v-model="marcando.observacao" type="text" placeholder="Local, horário, contato…" /></label>
        <p class="nota">Será criado <b>um atendimento por unidade</b>, todos na mesma data e com a mesma clínica.</p>
        <p v-if="erroForm" class="erro" role="alert">{{ erroForm }}</p>
        <div class="acoes">
          <button type="button" class="fantasma" @click="marcando = null">Cancelar</button>
          <button type="submit" class="primario" :disabled="salvando || !marcando.data || !marcando.unidades.length">
            {{ salvando ? 'Salvando…' : `Marcar ${marcando.unidades.length || ''} atendimento(s)` }}</button>
        </div>
      </form>
    </div>
  </main>
</template>

<style scoped>
.cabecalho { margin-bottom: 16px; }
.bloco { margin-top: 16px; }
.abas { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 16px; }
.abas button { display: flex; align-items: center; gap: 10px; padding: 10px 16px; background: var(--superficie); text-align: left; border-radius: 10px; }
.abas button.ativa { background: var(--apoio-fundo); border-color: var(--destaque); }
.aba-texto { display: flex; flex-direction: column; }
.aba-texto small { color: var(--texto-2); font-size: 12px; }
.abas .passo { margin-right: 0; }
.barra { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; margin-bottom: 8px; }
.barra.conteudo { align-items: center; justify-content: flex-start; gap: 12px; margin: 12px 0 8px; }
.filtros { display: flex; gap: 12px; flex-wrap: wrap; align-items: flex-end; }
.filtros label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.dica { font-size: 12.5px; align-self: center; }
.segmento { display: flex; gap: 4px; }
.segmento button { padding: 5px 12px; font-size: 13px; background: var(--superficie); }
.segmento button.ativo { background: var(--marca); border-color: var(--destaque); color: #fff; font-weight: 600; }
.kpi.destaque { background: var(--marca); border-color: var(--destaque); }
.kpi.destaque .rotulo, .kpi.destaque .nota { color: rgba(255, 255, 255, .8); }
.kpi.destaque .valor { color: #fff; }
.atualizando { opacity: .6; }
.passo { display: inline-grid; place-items: center; width: 22px; height: 22px; border-radius: 99px; background: var(--marca); color: #fff; font-size: 12px; font-weight: 700; margin-right: 6px; }
.vazio { background: var(--superficie-2); border-radius: 10px; padding: 12px; font-size: 13px; color: var(--texto-2); margin: 10px 0 0; }
.nota { font-size: 12px; color: var(--texto-2); margin: 10px 0 0; }
.tabela-azul td { font-size: 13px; }
.num { text-align: right; font-variant-numeric: tabular-nums; }
tr.empresa { cursor: pointer; background: var(--superficie-2); }
tr.empresa:hover { background: var(--apoio-fundo); }
.seta { display: inline-block; width: 14px; color: var(--destaque); }
.recuo { padding-left: 14px !important; }
.acoes-linha { display: flex; gap: 6px; justify-content: flex-end; flex-wrap: nowrap; }
.acoes-linha button { font-size: 12.5px; padding: 4px 10px; white-space: nowrap; }
button.secundario { background: var(--superficie); color: var(--destaque); border-color: var(--destaque); font-weight: 600; }
.selecao { background: var(--fundo-fff8e6); border: 1px solid var(--borda-f3d79a); border-radius: 10px; padding: 10px 14px; margin: 12px 0; display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 13.5px; }
.selo { background: var(--apoio-fundo); color: var(--destaque); border-radius: 6px; padding: 1px 8px; font-size: 12px; font-weight: 600; }
.selo.feito { background: var(--fundo-eaf7ea); color: var(--texto-087a08); }
.obs { font-size: 12px; }
.fundo { position: fixed; inset: 0; background: rgba(15, 30, 45, .45); display: grid; place-items: center; z-index: 50; padding: 16px; overflow-y: auto; }
.janela { width: min(580px, 100%); display: flex; flex-direction: column; gap: 10px; }
.janela label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; font-weight: 600; }
.janela label.marca { flex-direction: row; align-items: center; gap: 6px; font-weight: 400; }
.janela input[type='text'], .janela input[type='date'] { width: 100%; box-sizing: border-box; font: inherit; font-weight: 400; }
.janela .autocompletar { max-width: none; min-width: 0; }
.duas-colunas { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.chips-area { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.chip { max-width: 100%; display: inline-flex; gap: 6px; align-items: center; background: var(--apoio-fundo); color: var(--texto-apoio); border-radius: 99px; padding: 3px 4px 3px 10px; font-size: 12.5px; font-weight: 600; }
.chip b { font-weight: 400; color: var(--texto-2); white-space: nowrap; }
.chip i { font-style: normal; padding: 0 6px; cursor: pointer; }
.chips-area .nota { width: 100%; margin: 2px 0 0; }
.fantasma.esq { align-self: flex-start; padding-left: 0; color: var(--destaque); }
.acoes { display: flex; justify-content: flex-end; gap: 8px; }
</style>
