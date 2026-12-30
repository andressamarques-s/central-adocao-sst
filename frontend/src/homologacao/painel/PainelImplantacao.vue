<script setup>
// Painel de implantação: filtros, indicadores, mapa e gráficos. O servidor manda uma linha por unidade
// (views_painel.py) e as somas são feitas aqui.
import { computed, reactive, ref, watch } from 'vue'
import { api, salvarArquivo } from '../../api.js'
import { dataBr } from '../../periodo.js'
import { pode } from '../../sessao.js'
import FaixaAviso from '../componentes/FaixaAviso.vue'
import Selo from '../componentes/Selo.vue'
import { mensagemDe } from '../dados.js'
import { contar, linhasDoPainel, MESES, porcento } from './calculo.js'
import { GRAFICOS } from './config.js'
import EditorGrafico from './EditorGrafico.vue'
import GraficoPainel from './GraficoPainel.vue'

const ABAS = { geral: 'Visão geral', carteiras: 'Carteiras', tecnico: 'Técnico', treino: 'Treinamento' }
const FILTROS = [['uniao', 'União'], ['associacao', 'Associação'], ['instituicao', 'Empresa'], ['unidadeNome', 'Unidade'], ['uf', 'Estado'], ['cidade', 'Cidade'], ['resp', 'Responsável']]

const dados = ref(null)
const carregando = ref(true)
const falha = ref('')
const aba = ref('geral')
const ano = ref('')
const filtro = reactive({ uniao: '', associacao: '', instituicao: '', unidadeNome: '', uf: '', cidade: '', resp: '' })
const tecnico = ref('')
const treino = ref('')

async function carregar() {
  carregando.value = true
  try {
    dados.value = await api.homPainel({ ano: ano.value })
    ano.value = dados.value.ano
    falha.value = ''
  } catch (e) {
    falha.value = mensagemDe(e)
  } finally {
    carregando.value = false
  }
}
carregar()
function trocarAno(novo) {
  ano.value = Number(novo)
  limpar()
  carregar()
}

// Botão Editar: o desenho original, por cima o que foi salvo para todos, por cima o que esta pessoa está mexendo
const salvos = ref({})
const ajustes = reactive({})
const podeSalvar = ref(false)
const editando = ref('')
const salvando = ref(false)
const erroEdicao = ref('')
const falhaGraficos = ref('')
api.homPainelGraficos()
  .then((r) => { salvos.value = r.graficos || {}; podeSalvar.value = !!r.pode_salvar })
  .catch((e) => { falhaGraficos.value = mensagemDe(e) })
const configs = computed(() => Object.fromEntries(Object.entries(GRAFICOS).map(([id, original]) => [id, { ...original, ...salvos.value[id], ...ajustes[id] }])))
watch(aba, () => { editando.value = '' })
function editar(id) {
  erroEdicao.value = ''
  editando.value = id
}
const mudar = (mudancas) => { ajustes[editando.value] = { ...ajustes[editando.value], ...mudancas } }
async function comServidor(pedido) {
  salvando.value = true
  erroEdicao.value = ''
  try {
    await pedido()
  } catch (e) {
    erroEdicao.value = mensagemDe(e)
  } finally {
    salvando.value = false
  }
}
const salvar = () => comServidor(async () => {
  const id = editando.value
  const { config } = await api.homSalvarGrafico(id, configs.value[id])
  salvos.value = { ...salvos.value, [id]: config }
  delete ajustes[id]
})
function voltarAoOriginal() {
  const id = editando.value
  if (!window.confirm('Voltar este gráfico ao desenho original para todo mundo?')) return
  comServidor(async () => {
    await api.homRestaurarGrafico(id)
    const { [id]: removido, ...resto } = salvos.value
    salvos.value = resto
    delete ajustes[id]
  })
}

const baixando = ref(false)
async function baixarUnidades() {
  baixando.value = true
  falhaGraficos.value = ''
  try {
    salvarArquivo(await api.homPainelUnidades())
  } catch (e) {
    falhaGraficos.value = mensagemDe(e)
  } finally {
    baixando.value = false
  }
}

const linhas = computed(() => (dados.value ? linhasDoPainel(dados.value) : []))
const todasUnioes = computed(() => ordenar(linhas.value.map((l) => l.uniao)))
const passa = (l, chave, valor) => !valor || (chave === 'resp' ? l.responsaveis.includes(valor) : l[chave] === valor)
// Na aba Técnico vale o seletor "Técnico". O filtro Responsável junto limitaria o que ele fez à própria carteira
const filtrosDaAba = computed(() => (aba.value === 'tecnico' ? FILTROS.filter(([chave]) => chave !== 'resp') : FILTROS))
const filtradas = computed(() => linhas.value.filter((l) => filtrosDaAba.value.every(([chave]) => passa(l, chave, filtro[chave]))))
const ordenar = (lista) => [...new Set(lista)].sort((a, b) => a.localeCompare(b, 'pt-BR'))
// Cada lista mostra o que existe com os outros filtros já escolhidos
const opcoes = computed(() => Object.fromEntries(FILTROS.map(([chave]) => {
  // Hierarquia: a Unidade escolhida não prende a lista de União, Associação e Empresa (dá para trocar direto)
  const acima = ['uniao', 'associacao', 'instituicao'].includes(chave)
  const outras = linhas.value.filter((l) => filtrosDaAba.value.every(([c]) => c === chave || (acima && c === 'unidadeNome') || passa(l, c, filtro[c])))
  return [chave, ordenar(outras.flatMap((l) => (chave === 'resp' ? l.responsaveis : [l[chave]])))]
})))
// Trocou outro filtro e a unidade ou cidade escolhida deixou de existir: limpa, para a tela não ficar vazia
watch(opcoes, (lista) => {
  for (const chave of ['unidadeNome', 'cidade']) if (filtro[chave] && !lista[chave].includes(filtro[chave])) filtro[chave] = ''
})

// Clique numa coluna: filtra pelo que ela mostra; clicar de novo desfaz. O gráfico do mês clicado continua com todos
const mesEscolhido = ref(null) // { campo: 'mesFeito' | 'mesPrevisto', mes, de: gráfico clicado }
const temFiltro = computed(() => Object.values(filtro).some(Boolean) || !!mesEscolhido.value)
function limpar() {
  for (const chave in filtro) filtro[chave] = ''
  mesEscolhido.value = null
}
watch(aba, () => { mesEscolhido.value = null })
function escolher(id, { grupo, valor, metrica }) {
  if (grupo === 'mes') {
    const novo = { campo: metrica === 'realizados' ? 'mesFeito' : 'mesPrevisto', mes: MESES.indexOf(valor), de: id }
    const atual = mesEscolhido.value
    mesEscolhido.value = atual && atual.mes === novo.mes && atual.campo === novo.campo ? null : novo
    return
  }
  const chave = grupo === 'estado' ? 'uf' : grupo
  if (!filtrosDaAba.value.some(([c]) => c === chave)) return
  filtro[chave] = filtro[chave] === valor ? '' : valor
  if (chave === 'uf') filtro.cidade = ''
}
const noMes = (lista, grafico = '') => {
  const m = mesEscolhido.value
  return !m || m.de === grafico ? lista : lista.filter((l) => l[m.campo] === m.mes)
}
const marcado = (id) => (id === 'mapa' ? filtro.uf : mesEscolhido.value?.de === id ? MESES[mesEscolhido.value.mes] : '')
const rotuloDoMes = computed(() => (mesEscolhido.value
  ? `${mesEscolhido.value.campo === 'mesFeito' ? 'Realizados' : 'Previstos'} em ${MESES[mesEscolhido.value.mes]}` : ''))

const contexto = computed(() => {
  const hoje = dados.value?.hoje || ''
  const anoAtual = Number(hoje.slice(0, 4))
  const ultimoMes = !dados.value || dados.value.ano < anoAtual ? 11 : dados.value.ano > anoAtual ? -1 : Number(hoje.slice(5, 7)) - 1
  return { treinos: (dados.value?.treinamentos || []).map((t) => t.nome), ultimoMes }
})

// Técnico: quem está numa carteira ou já realizou algum treinamento
const tecnicos = computed(() => ordenar(filtradas.value.flatMap((l) => [...l.responsaveis, l.quem]).filter((n) => n && !n.startsWith('Sem '))))
watch(tecnicos, (lista) => { if (!lista.includes(tecnico.value)) tecnico.value = lista[0] || '' }, { immediate: true })
// quem já estava filtrando por um responsável chega na aba com essa pessoa escolhida
watch(aba, (nova) => { if (nova === 'tecnico' && tecnicos.value.includes(filtro.resp)) tecnico.value = filtro.resp })
const daCarteira = computed(() => filtradas.value.filter((l) => l.responsaveis.includes(tecnico.value)))
const feitasPeloTecnico = computed(() => filtradas.value.filter((l) => l.quem === tecnico.value && l.situacao === 'realizado'))

watch(() => contexto.value.treinos, (lista) => { if (!lista.includes(treino.value)) treino.value = lista[0] || '' }, { immediate: true })
const doTreino = computed(() => filtradas.value.filter((l) => l.treino === treino.value))
// "Não se aplica": unidades que aparecem nos filtros e não têm o treinamento escolhido na conta
const naoSeAplica = computed(() => {
  const chave = dados.value?.treinamentos.find((t) => t.nome === treino.value)?.chave
  const unidades = new Set(filtradas.value.map((l) => l.unidade))
  return [...unidades].filter((i) => dados.value.unidades[i].fora.includes(chave)).length
})

const cartao = (rotulo, valor, nota, cor, parte = 100) => ({ rotulo, valor, nota, cor, parte })
const indicadores = computed(() => {
  const resumo = (lista) => {
    const [total, feitos, pendentes, atrasados] = [lista.length, contar(lista, 'realizados'), contar(lista, 'pendentes'), contar(lista, 'atrasados')]
    return { total, feitos, pendentes, atrasados, unidades: new Set(lista.map((l) => l.unidade)).size, semData: contar(lista, 'semdata') }
  }
  if (aba.value === 'tecnico') {
    const r = resumo(noMes(daCarteira.value))
    return [
      cartao('Realizados pelo técnico', noMes(feitasPeloTecnico.value).length, 'em qualquer carteira', '#1f6fa8'),
      cartao('Previstos na carteira', r.total, `${r.unidades} unidades`, '#8592a6'),
      cartao('Realizados na carteira', r.feitos, `${porcento(r.feitos, r.total)}% dos previstos`, '#1f8a5b', porcento(r.feitos, r.total)),
      cartao('Pendentes na carteira', r.pendentes, `${r.atrasados} atrasados`, '#c2362b', porcento(r.pendentes, r.total)),
    ]
  }
  const r = resumo(noMes(aba.value === 'treino' ? doTreino.value : filtradas.value))
  return [
    cartao('Previstos', r.total, `${r.unidades} unidades`, '#8592a6'),
    cartao('Realizados', r.feitos, `${porcento(r.feitos, r.total)}% dos previstos`, '#1f8a5b', porcento(r.feitos, r.total)),
    cartao('Pendentes', r.pendentes, `${r.semData} sem data`, '#c2362b', porcento(r.pendentes, r.total)),
    aba.value === 'treino'
      ? cartao('Não se aplica', naoSeAplica.value, 'unidades', '#d98400', 0)
      : cartao('Atrasados', r.atrasados, 'a data prevista passou', '#d98400', porcento(r.atrasados, r.total)),
  ]
})

// Listas
const limite = ref(100)
watch([aba, treino, () => ({ ...filtro })], () => { limite.value = 100 })
const unidadesPendentes = computed(() => {
  const mapa = new Map()
  for (const l of noMes(aba.value === 'tecnico' ? daCarteira.value : filtradas.value)) {
    if (l.situacao === 'realizado') continue
    if (!mapa.has(l.unidade)) mapa.set(l.unidade, { ...l, treinos: [] })
    mapa.get(l.unidade).treinos.push(l.treino)
  }
  return [...mapa.values()].sort((a, b) => b.treinos.length - a.treinos.length || a.nome.localeCompare(b.nome, 'pt-BR'))
})
const situacaoPorUnidade = computed(() => [...noMes(doTreino.value)].sort((a, b) => (a.situacao === 'realizado') - (b.situacao === 'realizado') || a.nome.localeCompare(b.nome, 'pt-BR')))
const prazos = computed(() => noMes(doTreino.value).filter((l) => l.prevista).sort((a, b) => a.prevista.localeCompare(b.prevista)))
function prazo(l) {
  if (l.realizada) return l.realizada <= l.prevista ? ['No prazo', 'info'] : ['Fora do prazo', 'revisao']
  return l.situacao === 'atrasado' ? ['Atrasado', 'revisao'] : ['A fazer', 'info']
}
const numero = (v) => v.toLocaleString('pt-BR')
</script>

<template>
  <FaixaAviso v-if="falha || falhaGraficos" tom="alerta" class="aviso">{{ falha || falhaGraficos }}</FaixaAviso>
  <p v-if="!dados && carregando" class="fraco">Carregando…</p>

  <template v-if="dados">
    <div class="filtros">
      <label>Ano
        <select :value="ano" @change="trocarAno($event.target.value)">
          <option v-for="a in dados.anos" :key="a" :value="a">{{ a }}{{ a <= 2026 ? ' (planilha)' : '' }}</option>
        </select>
      </label>
      <label v-for="[chave, rotulo] in filtrosDaAba" :key="chave">{{ rotulo }}
        <select v-model="filtro[chave]">
          <option value="">Todos</option>
          <option v-for="o in opcoes[chave]" :key="o" :value="o">{{ o }}</option>
        </select>
      </label>
      <button v-if="mesEscolhido" type="button" class="h-botao mes" :aria-label="`Retirar o filtro ${rotuloDoMes}`" @click="mesEscolhido = null">{{ rotuloDoMes }} ✕</button>
      <button type="button" class="h-botao" :disabled="!temFiltro" @click="limpar">Limpar filtros</button>
      <button v-if="!dados.da_planilha && pode('consulta_treinamentos', 'exportar')" type="button" class="h-botao" :disabled="baixando" @click="baixarUnidades">
        {{ baixando ? 'Gerando…' : 'Baixar empresas e unidades' }}
      </button>
    </div>

    <div class="abas" role="tablist">
      <button v-for="(rotulo, chave) in ABAS" :key="chave" type="button" role="tab" :aria-selected="aba === chave" @click="aba = chave">{{ rotulo }}</button>
      <label v-if="aba === 'tecnico'">Técnico <select v-model="tecnico"><option v-for="t in tecnicos" :key="t" :value="t">{{ t }}</option></select></label>
      <label v-if="aba === 'treino'">Treinamento <select v-model="treino"><option v-for="t in contexto.treinos" :key="t" :value="t">{{ t }}</option></select></label>
    </div>

    <div class="grade" :class="{ esmaecido: carregando }">
      <div v-for="i in indicadores" :key="i.rotulo" class="h-cartao kpi" :style="{ '--cor': i.cor }">
        <span>{{ i.rotulo }}</span>
        <b>{{ numero(i.valor) }}</b>
        <small>{{ i.nota }}</small>
        <i><u :style="{ width: i.parte + '%' }"></u></i>
      </div>

      <template v-if="aba === 'geral'">
        <GraficoPainel v-for="id in ['mapa', 'uniao', 'treino', 'geral', 'mes']" :key="id" :config="configs[id]" :linhas="noMes(filtradas, id)"
                       :contexto="contexto" :marcado="marcado(id)" @escolher="escolher(id, $event)" @editar="editar(id)" />
      </template>

      <template v-else-if="aba === 'carteiras'">
        <GraficoPainel :config="configs.carteiras" :linhas="noMes(filtradas, 'carteiras')" :contexto="contexto" :marcado="marcado('carteiras')"
                       @escolher="escolher('carteiras', $event)" @editar="editar('carteiras')" />
      </template>

      <template v-else-if="aba === 'tecnico'">
        <GraficoPainel :config="configs.tecGeral" :linhas="noMes(daCarteira, 'tecGeral')" :contexto="contexto" @editar="editar('tecGeral')" />
        <GraficoPainel :config="configs.tecFeitos" :linhas="noMes(feitasPeloTecnico, 'tecFeitos')" :contexto="contexto" :marcado="marcado('tecFeitos')"
                       @escolher="escolher('tecFeitos', $event)" @editar="editar('tecFeitos')" />
        <GraficoPainel :config="configs.tecPrevistos" :linhas="noMes(daCarteira, 'tecPrevistos')" :contexto="contexto" :marcado="marcado('tecPrevistos')"
                       @escolher="escolher('tecPrevistos', $event)" @editar="editar('tecPrevistos')" />
      </template>

      <template v-else>
        <section class="h-cartao lista larga">
          <h2>Situação por unidade <small>{{ numero(situacaoPorUnidade.length) }}</small></h2>
          <div class="rolagem">
            <table>
              <thead><tr><th>Associação</th><th>Unidade</th><th>União</th><th>Responsável</th><th>Feito?</th></tr></thead>
              <tbody>
                <tr v-for="(l, i) in situacaoPorUnidade.slice(0, limite)" :key="i">
                  <td>{{ l.associacao }}</td><td>{{ l.nome }}</td><td>{{ l.uniao }}</td><td>{{ l.responsaveis.join(', ') }}</td>
                  <td><Selo :tom="l.situacao === 'realizado' ? 'info' : 'revisao'">{{ l.situacao === 'realizado' ? 'Sim' : 'Não' }}</Selo></td>
                </tr>
              </tbody>
            </table>
            <button v-if="situacaoPorUnidade.length > limite" type="button" class="h-botao mais" @click="limite += 100">Mostrar mais</button>
          </div>
        </section>
        <section class="h-cartao lista estreita">
          <h2>Acompanhamento de prazo <small>{{ numero(prazos.length) }}</small></h2>
          <p v-if="!prazos.length" class="fraco">Nenhuma data marcada para este treinamento.</p>
          <div v-else class="rolagem">
            <table>
              <thead><tr><th>Unidade</th><th>Previsão</th><th>Realização</th><th>Prazo</th></tr></thead>
              <tbody>
                <tr v-for="(l, i) in prazos.slice(0, limite)" :key="i">
                  <td>{{ l.nome }}</td><td>{{ dataBr(l.prevista) }}</td><td>{{ dataBr(l.realizada) }}</td><td><Selo :tom="prazo(l)[1]">{{ prazo(l)[0] }}</Selo></td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
        <GraficoPainel :config="configs.porResponsavel" :linhas="noMes(doTreino, 'porResponsavel')" :contexto="contexto" :marcado="marcado('porResponsavel')"
                       @escolher="escolher('porResponsavel', $event)" @editar="editar('porResponsavel')" />
        <GraficoPainel :config="configs.pendentesUniao" :linhas="noMes(doTreino, 'pendentesUniao')" :contexto="contexto" :marcado="marcado('pendentesUniao')"
                       @escolher="escolher('pendentesUniao', $event)" @editar="editar('pendentesUniao')" />
      </template>

      <section v-if="aba === 'carteiras' || aba === 'tecnico'" class="h-cartao lista inteira">
        <h2>{{ aba === 'tecnico' ? 'Treinamentos faltantes' : 'Unidades com treinamento pendente' }} <small>{{ numero(unidadesPendentes.length) }}</small></h2>
        <div class="rolagem">
          <table>
            <thead><tr><th>Unidade</th><th>Estado</th><th>Responsável</th><th class="num">Faltam</th><th>Quais</th></tr></thead>
            <tbody>
              <tr v-for="u in unidadesPendentes.slice(0, limite)" :key="u.unidade">
                <td>{{ u.nome }}</td><td>{{ u.uf }}</td><td>{{ u.responsaveis.join(', ') }}</td><td class="num">{{ u.treinos.length }}</td><td>{{ u.treinos.join(', ') }}</td>
              </tr>
            </tbody>
          </table>
          <button v-if="unidadesPendentes.length > limite" type="button" class="h-botao mais" @click="limite += 100">Mostrar mais</button>
        </div>
      </section>
    </div>

    <EditorGrafico v-if="editando" :config="configs[editando]" :unioes="todasUnioes" :pode-salvar="podeSalvar" :ajustado="!!ajustes[editando]"
                   :salvo="!!salvos[editando]" :ocupado="salvando" :erro="erroEdicao" @mudar="mudar" @fechar="editando = ''"
                   @salvar="salvar" @desfazer="delete ajustes[editando]" @original="voltarAoOriginal" />
  </template>
</template>

<style scoped>
.aviso { margin-bottom: 14px; }
.filtros { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin-bottom: 12px; }
.filtros label { display: flex; flex-direction: column; gap: 3px; font-size: 11px; font-weight: 700; text-transform: uppercase; color: var(--texto-fraco); }
.filtros select { min-width: 140px; max-width: 220px; }
.mes { border-color: var(--destaque); color: var(--destaque); }
.abas { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; border-bottom: 1px solid var(--borda); margin-bottom: 12px; }
.abas button { background: none; border: 0; border-bottom: 3px solid transparent; padding: 8px 14px; font: inherit; font-weight: 700; color: var(--texto-2); cursor: pointer; }
.abas button[aria-selected='true'] { color: var(--destaque); border-bottom-color: var(--destaque); }
.abas label { margin-left: auto; display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 700; padding-bottom: 6px; }
.grade { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 12px; }
.esmaecido { opacity: .5; }
.kpi { grid-column: span 3; border-top: 4px solid var(--cor); padding: 12px 16px; }
.kpi span { font-size: 12px; font-weight: 700; text-transform: uppercase; color: var(--texto-fraco); }
.kpi b { display: block; font-size: 30px; line-height: 1.2; }
.kpi small { color: var(--texto-fraco); }
.kpi i { display: block; height: 6px; border-radius: 99px; background: var(--superficie-2); margin-top: 8px; }
.kpi u { display: block; height: 100%; border-radius: 99px; background: var(--cor); }
.lista { min-width: 0; padding: 14px 16px; }
.inteira { grid-column: 1 / -1; }
.larga { grid-column: span 7; }
.estreita { grid-column: span 5; }
.lista h2 { font-size: 14px; margin: 0 0 8px; color: var(--destaque); }
.lista h2 small { color: var(--texto-fraco); margin-left: 6px; }
.rolagem { max-height: 340px; overflow: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th { position: sticky; top: 0; background: var(--superficie-2); text-align: left; font-size: 11px; text-transform: uppercase; color: var(--texto-fraco); }
th, td { padding: 7px 9px; border-bottom: 1px solid var(--borda); text-align: left; vertical-align: top; }
.num { text-align: right; }
.mais { margin: 10px auto 0; display: flex; }
@media (max-width: 1000px) { .grade > * { grid-column: 1 / -1 !important; } }
@media (max-width: 1300px) and (min-width: 1001px) { .kpi { grid-column: span 3; } }
@media (max-width: 640px) { .filtros label, .filtros select { max-width: none; width: 100%; } }
</style>
