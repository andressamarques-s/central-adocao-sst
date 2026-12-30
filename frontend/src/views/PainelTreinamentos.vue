<script setup>
// Painel de presença: o que está na aba "Base de dados (Suporte)" da planilha, já lido pela Central.
import { computed, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api.js'
import FiltroTabela from '../components/FiltroTabela.vue'
import GraficoArea from '../components/GraficoArea.vue'
import GraficoPresencas from '../components/GraficoPresencas.vue'
import ListaMarcavel from '../components/ListaMarcavel.vue'
import RankingBarras from '../components/RankingBarras.vue'
import UnidadesSemTreinamento from '../components/UnidadesSemTreinamento.vue'
import { pode } from '../sessao.js'
import { corDaArea, usarFiltrosPresenca } from '../presenca.js'

const { opcoes, filtro, camposDisponiveis, unidadesDisponiveis, paraApi, limparExcedentes, carregarOpcoes, aoEscolherUniao } = usarFiltrosPresenca()
const dados = shallowRef(null)   // a tabela vem inteira (até milhares de linhas): sem reatividade linha a linha
const busca = ref('')
const pagina = ref(1)
const filtroColunas = ref({ busca: '', valores: {} })   // filtros por coluna, estilo planilha (components/FiltroTabela.vue)
const filtradas = ref([])
const SEM_LINHAS = []   // sempre o mesmo array: um novo a cada desenho faria o filtro reagir sem parar
const linhasDaTabela = computed(() => dados.value?.tabela ?? SEM_LINHAS)
// O CPF vem mascarado: não tem funil. A Linha não aparece na tabela.
const COLUNAS = [
  { rotulo: 'Data', valor: (l) => l.data_iso, tipo: 'data' },
  { rotulo: 'Nome', valor: (l) => l.nome },
  { rotulo: 'Campo', valor: (l) => l.campo },
  { rotulo: 'Unidade', valor: (l) => l.unidade },
  { rotulo: 'Profissional', valor: (l) => l.profissional },
  { rotulo: 'Treinamento', valor: (l) => l.treinamento },
]
const POR_PAGINA = 200
// O que foi clicado nos gráficos (como no Power BI): filtra a tela toda; clicar de novo no mesmo item tira. Cada gráfico mostra
// todas as suas opções e só destaca a escolhida.
const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']
const selecao = reactive({ periodo: null, treinamento: '', unidade: '', area: '', tipo: '' })   // periodo: { chave, inicio, fim, rotulo }
const haSelecao = computed(() => Object.values(selecao).some(Boolean))
const parametrosDaSelecao = () => {
  const p = {}
  if (selecao.periodo) { p.sel_inicio = selecao.periodo.inicio; p.sel_fim = selecao.periodo.fim }
  for (const chave of ['treinamento', 'unidade', 'area', 'tipo']) if (selecao[chave]) p[`sel_${chave}`] = selecao[chave]
  return p
}
const alternar = (chave, valor) => { selecao[chave] = selecao[chave] === valor ? '' : valor }
function escolherPeriodo(item) {   // item: { data, qtd } da barra clicada (um dia, ou o dia 1 do mês quando o gráfico é mensal)
  if (selecao.periodo?.chave === item.data) { selecao.periodo = null; return }
  const [a, m, d] = item.data.split('-').map(Number)
  const mensal = dados.value?.por_mes
  const fim = mensal ? new Date(a, m, 0).getDate() : d   // último dia do mês
  const dois = (n) => String(n).padStart(2, '0')
  selecao.periodo = { chave: item.data, inicio: item.data, fim: `${a}-${dois(m)}-${dois(fim)}`,
    rotulo: mensal ? `${MESES[m - 1]}/${String(a).slice(2)}` : `${dois(d)}/${dois(m)}/${a}` }
}
const limparSelecao = () => Object.assign(selecao, { periodo: null, treinamento: '', unidade: '', area: '', tipo: '' })
const ROTULOS_DA_SELECAO = [['periodo', 'Período'], ['treinamento', 'Treinamento'], ['unidade', 'Unidade'], ['area', 'Área'], ['tipo', 'Tipo de unidade']]
const chips = computed(() => ROTULOS_DA_SELECAO.filter(([c]) => selecao[c]).map(([c, nome]) => ({ chave: c, nome, valor: c === 'periodo' ? selecao.periodo.rotulo : selecao[c] })))
const carregando = ref(false)
const erro = ref('')
const aviso = ref('')
const sincronizando = ref(false)
const router = useRouter()
// "Relatório" no card: abre a tela de Relatórios com os mesmos filtros do painel, onde o PDF e o Excel são emitidos
const abrirRelatorioSemTreino = () => router.push({ path: '/treinamentos/relatorios', query: { indicador: 'sem-treinamento', filtros: JSON.stringify(paraApi.value) } })
let temporizador

async function carregar() {
  carregando.value = true
  erro.value = ''
  try {
    dados.value = await api.presencaPainel({ ...paraApi.value, busca: busca.value.trim() }, 1, true, parametrosDaSelecao())
  } catch (e) {
    erro.value = e.message
  } finally {
    carregando.value = false
  }
}

// Relê a aba da planilha agora, sem esperar a rotina das 6h30 e das 13h
async function sincronizar() {
  sincronizando.value = true
  erro.value = ''
  aviso.value = ''
  try {
    const r = await api.presencaSincronizar()
    aviso.value = `Planilha lida: ${r.registros.toLocaleString('pt-BR')} presenças (${r.novos} novas, ${r.alterados} alteradas, ${r.removidos} removidas).`
    await carregarOpcoes()
    await carregar()
  } catch (e) {
    erro.value = e.message
  } finally {
    sincronizando.value = false
  }
}

onMounted(async () => {
  try {
    await carregarOpcoes()
  } catch (e) {
    erro.value = e.message
  }
  await carregar()
})

// A busca digitada espera a pessoa parar de escrever.
// Mudou um filtro da tela: a seleção dos gráficos sai (o que foi clicado pode nem existir mais); ao sair, o watcher dela recarrega.
watch([paraApi], () => { limparExcedentes(); pagina.value = 1; if (haSelecao.value) limparSelecao(); else carregar() }, { deep: true })
watch(selecao, () => { pagina.value = 1; carregar() }, { deep: true })
watch(busca, () => { clearTimeout(temporizador); temporizador = setTimeout(() => { pagina.value = 1; carregar() }, 350) })
// Mudou o resultado do filtro das colunas: volta para a primeira página
watch(filtradas, () => { pagina.value = 1 })

const totalDePaginas = computed(() => Math.max(1, Math.ceil(filtradas.value.length / POR_PAGINA)))
const daPagina = computed(() => filtradas.value.slice((pagina.value - 1) * POR_PAGINA, pagina.value * POR_PAGINA))
const semTreino = computed(() => dados.value?.unidades_sem_treino)   // unidades da lista que ainda não têm treinamento
const g = computed(() => dados.value?.graficos)   // treinamentos, unidades, áreas e tipos: mesmas contas do relatório em PDF
const atualizadoEm = computed(() => (dados.value?.atualizado_em ? new Date(dados.value.atualizado_em).toLocaleString('pt-BR') : ''))
const CARTOES = [['registros', 'Registros'], ['colaboradores', 'Colaboradores'], ['unidades', 'Unidades'], ['treinamentos', 'Treinamentos']]
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>Painel de presença</h1>
        <p class="subtitulo">Presenças registradas na planilha do Suporte (aba “Base de dados (Suporte)”).
          <span v-if="atualizadoEm">Lida pela Central em {{ atualizadoEm }}.</span></p>
      </div>
      <div class="acoes">
        <button v-if="pode('presenca_painel', 'alteracao')" type="button" class="secundario" :disabled="sincronizando"
          title="Lê a planilha do Suporte agora e atualiza este painel" @click="sincronizar">
          {{ sincronizando ? 'Sincronizando…' : 'Sincronizar dados' }}
        </button>
        <router-link v-if="pode('presenca_relatorio', 'consulta')" class="botao-link" to="/treinamentos/relatorios">Gerar relatório</router-link>
      </div>
    </div>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-if="aviso" class="ok" role="status">{{ aviso }}</p>

    <section class="grade-kpi" :class="{ atualizando: carregando }" aria-label="Indicadores">
      <div v-for="[chave, nome] in CARTOES" :key="chave" class="cartao kpi">
        <div class="rotulo">{{ nome }}</div>
        <div class="valor">{{ (dados?.totais[chave] ?? 0).toLocaleString('pt-BR') }}</div>
      </div>
    </section>

    <section class="cartao filtros" aria-label="Filtros">
      <label class="campo"><span class="rotulo">União</span>
        <select v-model="filtro.uniao" @change="aoEscolherUniao">
          <option value="">Todas</option>
          <option v-for="u in opcoes.unioes" :key="u.id" :value="u.id">{{ u.nome }}</option>
        </select>
      </label>
      <ListaMarcavel v-model="filtro.campos" rotulo="Campo" :opcoes="camposDisponiveis" placeholder="Buscar campo" />
      <ListaMarcavel v-model="filtro.unidades" rotulo="Unidade" :opcoes="unidadesDisponiveis" placeholder="Buscar unidade" todos="Todas" />
      <ListaMarcavel v-model="filtro.treinamentos" rotulo="Treinamento" :opcoes="opcoes.treinamentos.map((t) => ({ valor: t, rotulo: t }))" placeholder="Buscar treinamento" />
      <div class="campo">
        <label class="campo"><span class="rotulo">Período</span>
          <select v-if="!filtro.personalizado" v-model="filtro.mes">
            <option value="">Todos os meses</option>
            <option v-for="m in opcoes.meses" :key="m.valor" :value="m.valor">{{ m.valor.split('-').reverse().join('/') }}</option>
          </select>
        </label>
        <div v-if="filtro.personalizado" class="duas"><input v-model="filtro.de" type="date" aria-label="De" /><input v-model="filtro.ate" type="date" aria-label="Até" /></div>
        <label class="marca"><input v-model="filtro.personalizado" type="checkbox" /> Período personalizado</label>
      </div>
    </section>

    <section v-if="haSelecao" class="selecao" role="status" aria-label="Seleção nos gráficos">
      <span class="fraco">Filtrando a tela por:</span>
      <button v-for="c in chips" :key="c.chave" type="button" class="chip" :title="`Tirar ${c.nome.toLowerCase()}`" @click="c.chave === 'periodo' ? (selecao.periodo = null) : (selecao[c.chave] = '')">
        <b>{{ c.nome }}:</b> {{ c.valor }} <span aria-hidden="true">×</span>
      </button>
      <button type="button" class="secundario" @click="limparSelecao">Limpar seleção</button>
    </section>

    <section class="cartao">
      <h2>Presenças por {{ dados?.por_mes ? 'mês' : 'dia' }}</h2>
      <GraficoPresencas v-if="dados?.serie.length" :serie="dados.serie" :por-mes="dados.por_mes" :selecionado="selecao.periodo?.chave || ''" @escolher="escolherPeriodo" />
      <p v-else class="fraco">Sem presenças com data para estes filtros.</p>
    </section>

    <section v-if="g?.base || haSelecao" class="graficos" :class="{ atualizando: carregando }" aria-label="Treinamentos, unidades e áreas">
      <div class="cartao">
        <h2>Treinamentos mais realizados</h2>
        <p class="fraco sub">{{ g.concentracao_treinamentos != null ? `Três treinamentos concentram ${g.concentracao_treinamentos}% de todos os registros` : 'Todos os treinamentos do período' }}</p>
        <RankingBarras :itens="g.treinamentos" :limite="8" com-cor nome-dos-itens="treinamentos" :selecionado="selecao.treinamento" @escolher="alternar('treinamento', $event)" />
        <div v-if="g.areas.length" class="legenda">
          <span v-for="a in g.areas" :key="a.sigla"><i :style="{ background: corDaArea(a) }" />{{ a.sigla }}<template v-if="a.nome"> – {{ a.nome }}</template></span>
        </div>
      </div>
      <div class="cartao">
        <h2>Unidades</h2>
        <p class="fraco sub">{{ g.unidades.length.toLocaleString('pt-BR') }} {{ g.unidades.length === 1 ? 'unidade' : 'unidades' }}, da maior para a menor participação<template v-if="g.concentracao_unidades != null"> · as 3 primeiras concentram {{ g.concentracao_unidades }}%</template></p>
        <RankingBarras :itens="g.unidades" :limite="8" :destaque="3" numerar busca nome-dos-itens="unidades" :selecionado="selecao.unidade" @escolher="alternar('unidade', $event)" />
      </div>
      <div v-if="g.areas.length" class="cartao">
        <h2>Por área</h2>
        <GraficoArea :areas="g.areas" :total="g.total_areas" :selecionado="selecao.area" @escolher="alternar('area', $event)" />
      </div>
      <div v-if="g.tipos.length" class="cartao">
        <h2>Por tipo de unidade</h2>
        <RankingBarras :itens="g.tipos" :limite="8" nome-dos-itens="tipos" :selecionado="selecao.tipo" @escolher="alternar('tipo', $event)" />
      </div>
      <div v-if="semTreino?.esperadas" class="cartao largo">
        <h2>Unidades sem presença registrada em treinamentos</h2>
        <UnidadesSemTreinamento :dados="semTreino" :pode-relatorio="pode('presenca_relatorio', 'consulta')" @relatorio="abrirRelatorioSemTreino" />
      </div>
      <p v-if="g.sem_treinamento" class="fraco nota">{{ g.sem_treinamento.toLocaleString('pt-BR') }} {{ g.sem_treinamento === 1 ? 'registro sem treinamento informado não entra' : 'registros sem treinamento informado não entram' }} nestes gráficos, como no relatório em PDF. Clique numa barra, fatia ou linha para filtrar a tela; clique de novo para tirar.</p>
    </section>

    <section class="cartao">
      <div class="topo-tabela">
        <h2>Base de dados (Suporte)</h2>
        <input v-model="busca" type="search" placeholder="Buscar por nome ou unidade" aria-label="Buscar por nome ou unidade" />
      </div>
      <FiltroTabela v-model:estado="filtroColunas" :linhas="linhasDaTabela" :colunas="COLUNAS" @filtradas="filtradas = $event">
        <div class="tabela-rolagem alta">
          <table class="tabela-azul">
            <thead><tr><th>Data</th><th>Nome</th><th>CPF</th><th>Campo</th><th>Unidade</th><th>Profissional</th><th>Treinamento</th></tr></thead>
            <tbody>
              <tr v-for="l in daPagina" :key="l.linha">
                <td>{{ l.data }}</td><td>{{ l.nome }}</td><td>{{ l.cpf }}</td><td>{{ l.campo }}</td>
                <td>{{ l.unidade }}</td><td>{{ l.profissional }}</td><td>{{ l.treinamento }}</td>
              </tr>
              <tr v-if="dados && !filtradas.length"><td colspan="7" class="fraco">Nenhum registro para estes filtros.</td></tr>
            </tbody>
          </table>
        </div>
      </FiltroTabela>
      <div class="rodape-tabela">
        <span class="fraco">Exibindo {{ daPagina.length }} de {{ filtradas.length.toLocaleString('pt-BR') }} registros · CPF mascarado</span>
        <span v-if="totalDePaginas > 1" class="paginas">
          <button type="button" :disabled="pagina <= 1" @click="pagina--">Anterior</button>
          <span>Página {{ pagina }} de {{ totalDePaginas }}</span>
          <button type="button" :disabled="pagina >= totalDePaginas" @click="pagina++">Próxima</button>
        </span>
      </div>
    </section>
  </main>
</template>

<style scoped>
.pagina { display: flex; flex-direction: column; gap: 16px; }
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; }
.botao-link { background: var(--marca); color: var(--destaque-texto); padding: 8px 16px; border-radius: 8px; font-weight: 600; text-decoration: none; }
.acoes { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.ok { background: #e3f2e6; color: #1b5e20; border-radius: 10px; padding: 12px 14px; font-weight: 600; margin: 0; }
.atualizando { opacity: 0.6; transition: opacity 0.15s; }
.filtros { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; align-items: start; }
.campo { display: flex; flex-direction: column; gap: 4px; }
.rotulo { font-weight: 600; font-size: 13px; }
.duas { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 6px; }
.duas input, .duas .campo { min-width: 0; width: 100%; box-sizing: border-box; }
.marca { display: flex; align-items: center; gap: 8px; font-size: 13px; margin-top: 6px; }
.selecao { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.chip { display: inline-flex; gap: 6px; align-items: center; background: var(--superficie-2); border: 1px solid var(--marca); border-radius: 999px; padding: 4px 12px; font-size: 13px; cursor: pointer; }
.chip:hover { background: var(--grade); }
.graficos { display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 16px; align-items: start; }
.graficos h2 { margin: 0 0 2px; }
.graficos .sub { margin: 0 0 12px; font-size: 13px; }
.graficos .nota { grid-column: 1 / -1; margin: 0; font-size: 12px; }
.graficos .largo { grid-column: 1 / -1; }
.legenda { display: flex; flex-wrap: wrap; gap: 6px 16px; margin-top: 12px; font-size: 11px; font-weight: 600; }
.legenda i { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px; }
.topo-tabela { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 12px; }
.topo-tabela input { min-width: 260px; }
.rodape-tabela { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-top: 10px; font-size: 13px; }
.paginas { display: flex; align-items: center; gap: 10px; }
td { font-size: 13px; }
</style>
