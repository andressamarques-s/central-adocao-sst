<script setup>
import FiltroPeriodo from '../components/FiltroPeriodo.vue'
import FiltroTabela from '../components/FiltroTabela.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, urlExportacao, urlExportacaoVarias } from '../api.js'
import AlertaDuplicados from '../components/AlertaDuplicados.vue'
import Autocompletar from '../components/Autocompletar.vue'
import AlertaVencimentos from '../components/AlertaVencimentos.vue'
import GraficoPrevistos from '../components/GraficoPrevistos.vue'
import { dataBr, hojeIso, PRESETS_VENCIMENTO } from '../periodo.js'
import { pode, podeDescartarDuplicidade } from '../sessao.js'

const route = useRoute()
const router = useRouter()

const MESES = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro']
const SITUACOES = {
  VENCIDO: { rotulo: 'Vencido', icone: '■', classe: 'cr' },
  'NO MES': { rotulo: 'No período', icone: '▲', classe: 'at' },
  'A VENCER': { rotulo: 'A vencer', icone: '○', classe: 'cz' },
  REALIZADO: { rotulo: 'Realizado', icone: '●', classe: 'ok' },
  'SEM DATA': { rotulo: 'Sem data', icone: '…', classe: 'cz' },
}
const POR_PAGINA = 200
// Ajuste manual da data "refazer em": escondido por decisão da equipe. Para voltar, troque para true (nada foi apagado).
const AJUSTE_MANUAL = false

const empresas = ref([])
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')
const limite = ref(POR_PAGINA)
// Busca e filtros das colunas da lista (components/FiltroTabela.vue)
const filtro = ref({ busca: '', valores: {} })
watch(filtro, () => { limite.value = POR_PAGINA })
// A exportação leva a unidade e a situação escolhidas no filtro (além do período)
const filtroUnidade = computed(() => filtro.value.valores.Unidade?.igual || '')
const filtroSituacao = computed(() => {
  const rotulo = filtro.value.valores['Situação']?.igual
  return Object.keys(SITUACOES).find((k) => SITUACOES[k].rotulo === rotulo) || ''
})
const mesPrevisto = (l) => (l.refazer ? MESES[Number(l.refazer.slice(5, 7)) - 1] : '')

// Sem empresa escolhida = todas as do usuário (a exportação continua por empresa)
const empresa = computed(() => route.query.empresa || '')

// Período dos vencimentos (padrão: este mês). Link antigo com ?mes=AAAA-MM vira o mês inteiro.
function mesInteiro(anoMes) {
  const [a, m] = anoMes.split('-').map(Number)
  return { inicio: `${anoMes}-01`, fim: new Date(Date.UTC(a, m, 0)).toISOString().slice(0, 10) }
}
const periodo = computed(() => {
  if (route.query.inicio && route.query.fim) return { inicio: route.query.inicio, fim: route.query.fim }
  return route.query.mes ? mesInteiro(route.query.mes) : PRESETS_VENCIMENTO[0].calcular(hojeIso())
})
// Antecipar: 3 ou 4 meses a mais no fim do período, para convocar com folga (ex.: exames in company)
const ANTECIPACOES = [0, 3, 4]
const antecipar = computed(() => (ANTECIPACOES.includes(Number(route.query.antecipar)) ? Number(route.query.antecipar) : 0))
function somarMeses(iso, meses) {
  const [a, m, d] = iso.split('-').map(Number)
  const alvo = new Date(Date.UTC(a, m - 1 + meses, 1))
  const ultimo = new Date(Date.UTC(alvo.getUTCFullYear(), alvo.getUTCMonth() + 1, 0)).getUTCDate()
  alvo.setUTCDate(Math.min(d, ultimo))
  return alvo.toISOString().slice(0, 10)
}
// O que vai para o servidor: o período com a antecipação somada no fim
const consulta = computed(() => ({ inicio: periodo.value.inicio, fim: somarMeses(periodo.value.fim, antecipar.value) }))
const nomePeriodo = computed(() => `${dataBr(consulta.value.inicio)} a ${dataBr(consulta.value.fim)}`)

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
    dados.value = empresa.value ? await api.convocacao(empresa.value, consulta.value) : await api.convocacaoTodas(consulta.value)
    limite.value = POR_PAGINA
  } catch (e) {
    erro.value = e.message === 'Erro 404' ? 'Empresa não encontrada ou sem acesso para o seu usuário.' : e.message
  } finally {
    carregando.value = false
  }
}
watch([empresa, consulta], carregar, { immediate: true })

function mudar(campos) {
  router.replace({ query: { ...route.query, ...campos } })
}
// Trocou de empresa: a unidade e a empresa escolhidas no filtro deixam de valer
watch(empresa, () => {
  const { Unidade, Empresa, ...valores } = filtro.value.valores
  filtro.value = { ...filtro.value, valores }
})

const linhas = computed(() => dados.value?.linhas || [])
const colunas = computed(() => [
  { rotulo: 'Funcionário', valor: (l) => l.funcionario },
  ...(empresa.value ? [] : [{ rotulo: 'Empresa', valor: (l) => l.empresa }]),
  { rotulo: 'Unidade', valor: (l) => l.unidade, lista: true, unico: true },
  { rotulo: 'Exame', valor: (l) => l.exame },
  { rotulo: 'Refazer em', valor: (l) => l.refazer, tipo: 'data' },
  { rotulo: 'Mês previsto', titulo: 'Mês prev.', valor: mesPrevisto, ordem: MESES },
  { rotulo: 'Situação', valor: (l) => SITUACOES[l.situacao]?.rotulo, lista: true, unico: true, ordem: Object.values(SITUACOES).map((s) => s.rotulo) },
  { rotulo: 'Último pedido', valor: (l) => l.ultimo_pedido, tipo: 'data' },
  { rotulo: 'Periodicidade', valor: (l) => l.periodicidade, tipo: 'num', semBusca: true },
  { rotulo: 'Cargo', valor: (l) => l.cargo },
  { rotulo: 'Admissão', valor: (l) => l.admissao, tipo: 'data' },
  { rotulo: 'CNPJ da unidade', valor: (l) => l.cnpj_unidade },
])
// Calendário de vencimentos: a unidade/empresa e um número por mês
const colunasCalendario = computed(() => [
  { rotulo: empresa.value ? 'Unidade' : 'Empresa', valor: (u) => u.unidade },
  ...(dados.value?.calendario.meses || []).map((m, i) => ({ rotulo: m, valor: (u) => u.valores[i], tipo: 'num', semBusca: true })),
])
const ind = computed(() => dados.value?.indicadores)
// % de funcionários com todos os exames do período feitos
const pctRealizado = computed(() => (ind.value?.previstos_funcionarios
  ? Math.round(ind.value.realizados_funcionarios / ind.value.previstos_funcionarios * 100) : null))
const n = (v) => (v ?? 0).toLocaleString('pt-BR')

// Calendário: tom do azul pela quantidade (mais escuro = mais exames)
const maxCalendario = computed(() => Math.max(1, ...(dados.value?.calendario.unidades || []).flatMap((u) => u.valores)))
function tom(v) {
  if (!v) return { background: 'var(--superficie-2)', color: 'var(--texto-fraco)' }
  const a = 0.12 + 0.8 * v / maxCalendario.value
  return { background: `rgba(0, 85, 140, ${a.toFixed(2)})`, color: a > 0.5 ? '#fff' : 'var(--texto)' }
}

// Ajuste do "refazer em" pela equipe (o SOC não permite corrigir): vale só neste sistema
const ajustando = ref(null)
const formAjuste = ref({ nova_data: '', motivo: '', observacao: '' })
const historico = ref([])
const salvandoAjuste = ref(false)
const erroAjuste = ref('')
async function abrirAjuste(l) {
  ajustando.value = l
  formAjuste.value = { nova_data: l.ajuste ? l.ajuste.nova_data : '', motivo: '', observacao: '' }
  erroAjuste.value = ''
  historico.value = []
  try {
    historico.value = (await api.historicoAjustes(l.empresa_codigo, l.funcionario_codigo, l.codigo_exame)).ajustes
  } catch (e) {
    erroAjuste.value = e.message
  }
}
async function salvarAjuste() {
  salvandoAjuste.value = true
  erroAjuste.value = ''
  try {
    const l = ajustando.value
    await api.ajustarConvocacao({ empresa: l.empresa_codigo, funcionario_codigo: l.funcionario_codigo, codigo_exame: l.codigo_exame,
      ...formAjuste.value })
    ajustando.value = null
    await carregar()
  } catch (e) {
    erroAjuste.value = e.message
  } finally {
    salvandoAjuste.value = false
  }
}
async function desfazerAjuste() {
  salvandoAjuste.value = true
  try {
    await api.desfazerAjuste(ajustando.value.ajuste.id)
    ajustando.value = null
    await carregar()
  } catch (e) {
    erroAjuste.value = e.message
  } finally {
    salvandoAjuste.value = false
  }
}
function textoAjuste(a) {
  return `Data no SOC: ${a.data_soc ? dataBr(a.data_soc) : 'sem data'}. Ajustada por ${a.por || 'equipe'} em ${dataBr(a.em)}. Motivo: ${a.motivo}${a.observacao ? ' - ' + a.observacao : ''}`
}

// Relatório de várias empresas: um arquivo só, com as empresas marcadas (nenhuma marcada = todas)
const painelVarias = ref(false)
const vFocar = { mounted: (el) => el.focus() } // o foco entra na janela (e o Esc passa a fechar)
const escolhidas = ref([])
const buscaEmpresa = ref('')
const semAcento = (s) => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
const empresasFiltradas = computed(() => empresas.value.filter((e) =>
  !buscaEmpresa.value || semAcento(`${e.codigo} ${e.nome}`).includes(semAcento(buscaEmpresa.value))))
function marcarTodas(marcar) {
  const visiveis = empresasFiltradas.value.map((e) => e.codigo)
  escolhidas.value = marcar ? [...new Set([...escolhidas.value, ...visiveis])] : escolhidas.value.filter((c) => !visiveis.includes(c))
}
function exportarVarias(formato) {
  window.location.href = urlExportacaoVarias(escolhidas.value, {
    ...consulta.value, formato,
    unidade: filtroUnidade.value, situacao: filtroSituacao.value,
  })
}

function exportar(formato) {
  window.location.href = urlExportacao(empresa.value, {
    ...consulta.value, formato,
    unidade: filtroUnidade.value, situacao: filtroSituacao.value,
  })
}
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>Convocação de exames</h1>
        <p class="subtitulo">
          Exames clínicos vencidos e a vencer.
          <template v-if="dados?.atualizado_em"> Dados do SOC de {{ dataBr(dados.atualizado_em.slice(0, 10)) }}.</template>
        </p>
      </div>
      <div class="filtros">
        <label>
          <span class="fraco">Empresa</span>
          <Autocompletar :model-value="empresa" :opcoes="empresas" vazio="Todas" rotulo="Empresa"
            @update:model-value="v => mudar({ empresa: v || undefined })" />
        </label>
        <FiltroPeriodo :inicio="periodo.inicio" :fim="periodo.fim" :presets="PRESETS_VENCIMENTO"
                       @mudar="(p) => mudar({ ...p, mes: undefined })" />
        <label>
          <span class="fraco">Antecipar</span>
          <select :value="antecipar" @change="mudar({ antecipar: Number($event.target.value) || undefined })" aria-label="Antecipar a convocação">
            <option :value="0">Não</option>
            <option v-for="m in ANTECIPACOES.slice(1)" :key="m" :value="m">{{ m }} meses</option>
          </select>
        </label>
        <template v-if="pode('convocacao', 'exportar')">
          <template v-if="dados?.pode_exportar">
            <button type="button" class="secundario" @click="exportar('xlsx')">Exportar Excel</button>
            <button type="button" class="primario" @click="exportar('pdf')">Exportar PDF</button>
          </template>
          <button v-else-if="dados?.pode_exportar_varias && !empresa" type="button" class="secundario" aria-haspopup="dialog"
                  @click="painelVarias = true">Exportar várias empresas</button>
          <span v-else-if="dados && !empresa" class="fraco nota-exportar">Para exportar, escolha uma empresa.</span>
        </template>
      </div>
    </div>

    <!-- Janela do relatório de várias empresas -->
    <div v-if="painelVarias && dados?.pode_exportar_varias && !empresa" class="fundo-modal" @click.self="painelVarias = false"
         @keydown.esc="painelVarias = false">
      <div class="cartao modal-varias" role="dialog" aria-modal="true" aria-labelledby="titulo-varias">
        <div class="topo-varias">
          <div>
            <h2 id="titulo-varias">Relatório de várias empresas</h2>
            <p class="fraco">Um único arquivo de {{ nomePeriodo }}, com o resumo de exames por empresa e os filtros da tela (unidade, situação e período).</p>
          </div>
          <button type="button" class="fantasma" aria-label="Fechar" @click="painelVarias = false">✕</button>
        </div>
        <div class="linha-varias">
          <input v-model="buscaEmpresa" v-focar type="search" placeholder="Buscar empresa por nome ou código" aria-label="Buscar empresa" />
          <button type="button" class="fantasma" @click="marcarTodas(true)">Marcar as listadas</button>
          <button type="button" class="fantasma" @click="marcarTodas(false)">Desmarcar as listadas</button>
        </div>
        <div class="lista-empresas">
          <label v-for="e in empresasFiltradas" :key="e.codigo" :class="{ marcada: escolhidas.includes(e.codigo) }">
            <input v-model="escolhidas" type="checkbox" :value="e.codigo" />
            <span>{{ e.nome }} <small class="fraco">{{ e.codigo }}</small></span>
          </label>
          <p v-if="!empresasFiltradas.length" class="fraco">Nenhuma empresa encontrada.</p>
        </div>
        <div class="rodape-varias">
          <span><b>{{ escolhidas.length ? `${escolhidas.length} marcada(s)` : `Nenhuma marcada: entram todas (${empresas.length})` }}</b>
            <span class="fraco detalhe-soc">Os CPFs vêm do SOC na hora, então pode levar um pouco.</span></span>
          <span class="espaco"></span>
          <button type="button" class="secundario" @click="painelVarias = false">Cancelar</button>
          <button type="button" class="secundario" @click="exportarVarias('xlsx')">Exportar Excel</button>
          <button type="button" class="primario" @click="exportarVarias('pdf')">Exportar PDF</button>
        </div>
      </div>
    </div>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !dados" class="fraco">Carregando…</p>
    <p v-else-if="dados && !dados.linhas.length" class="cartao">
      {{ empresa ? 'Esta empresa ainda não tem' : 'Nenhuma empresa tem' }} convocação gravada. A sincronização da convocação roda uma vez por semana.
    </p>

    <template v-if="dados && dados.linhas.length">
      <section class="grade-kpi" :class="{ atualizando: carregando }">
        <div class="cartao kpi destaque">
          <div class="rotulo">Previstos de {{ nomePeriodo }}</div>
          <div class="valor">{{ n(ind.previstos_funcionarios) }} <small>funcionários</small></div>
          <div class="nota">{{ n(ind.previstos) }} exames com "refazer em" no período</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Realizados</div>
          <div class="valor">{{ n(ind.realizados_funcionarios) }} <small>funcionários<template v-if="pctRealizado !== null"> · {{ pctRealizado }}%</template></small></div>
          <div class="barra"><i :style="{ width: (pctRealizado || 0) + '%' }"></i></div>
          <div class="nota">fizeram todos os exames previstos · {{ n(ind.realizados) }} exames feitos até hoje</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Não realizados</div>
          <div class="valor">{{ n(ind.nao_realizados_funcionarios) }} <small>funcionários</small></div>
          <div class="nota">com algum exame pendente · {{ n(ind.nao_realizados) }} exames pendentes no período</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Vencidos antes do período</div>
          <div class="valor vermelho">{{ n(ind.vencidos_anteriores_funcionarios) }} <small>funcionários</small></div>
          <div class="nota">{{ n(ind.vencidos_anteriores) }} exames que continuam em aberto</div>
        </div>
      </section>

      <AlertaVencimentos class="bloco" :alerta="dados.alerta" />
      <AlertaDuplicados v-if="dados.duplicados?.length" class="bloco" :grupos="dados.duplicados" :pode-descartar="dados.pode_ajustar && podeDescartarDuplicidade()"
                        :mostrar-empresa="!empresa" @descartado="carregar" />

      <div class="duas bloco">
        <section class="cartao">
          <h2>Calendário de vencimentos</h2>
          <p class="subtitulo">Exames a vencer por {{ empresa ? 'unidade' : 'empresa' }} nos próximos 6 meses. Mais escuro = mais exames.</p>
          <FiltroTabela :linhas="dados.calendario.unidades" :colunas="colunasCalendario" v-slot="{ linhas: visiveis }">
            <div class="tabela-rolagem">
              <table class="calendario">
                <thead><tr><th>{{ empresa ? 'Unidade' : 'Empresa' }}</th><th v-for="m in dados.calendario.meses" :key="m" class="centro">{{ m }}</th></tr></thead>
                <tbody>
                  <tr v-for="u in visiveis.slice(0, 12)" :key="u.unidade">
                    <th>{{ u.unidade }}</th>
                    <td v-for="(v, i) in u.valores" :key="i" class="numero" :style="tom(v)"
                        :title="`${u.unidade} · ${dados.calendario.meses[i]}: ${v} exame(s)`">{{ v || '' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-if="visiveis.length > 12" class="fraco nota-pe">Mostrando as 12 {{ empresa ? 'unidades' : 'empresas' }} com mais vencimentos.</p>
          </FiltroTabela>
        </section>
        <section class="cartao">
          <h2>Previstos × realizados</h2>
          <p class="subtitulo">Últimos 6 meses.</p>
          <GraficoPrevistos :serie="dados.serie" />
        </section>
      </div>

      <section class="cartao bloco">
        <div class="barra-tabela">
          <div>
            <h2>Funcionários a convocar</h2>
            <p class="subtitulo">{{ linhas.length.toLocaleString('pt-BR') }} exames.<template v-if="empresa"> A exportação leva o período, a unidade e a situação escolhidos.</template></p>
          </div>
        </div>
        <FiltroTabela v-model:estado="filtro" :linhas="linhas" :colunas="colunas" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem alta">
            <!-- Na tela, o que mais se usa vem primeiro; o Excel/PDF seguem a ordem da planilha -->
            <table class="tabela-azul">
              <thead>
                <tr>
                  <th>Funcionário</th>
                  <th v-if="!empresa">Empresa</th>
                  <th>Unidade</th>
                  <th>Exame</th>
                  <th>Refazer em</th>
                  <th class="mes">Mês prev.</th>
                  <th>Situação</th>
                  <th>Último pedido</th>
                  <th>Periodicidade</th>
                  <th>Cargo</th>
                  <th>Admissão</th>
                  <th>CNPJ da unidade</th>
                  <th v-if="AJUSTE_MANUAL && dados.pode_ajustar && (pode('convocacao', 'inclusao') || pode('convocacao', 'exclusao'))"></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(l, i) in visiveis.slice(0, limite)" :key="i">
                  <td class="forte">{{ l.funcionario }}</td>
                  <td v-if="!empresa">{{ l.empresa }}</td>
                  <td>{{ l.unidade }}</td>
                  <td :title="l.origem ? 'Origem: ' + l.origem : ''">{{ l.exame }}</td>
                  <td v-if="l.ajuste" class="numero ajustada" :title="textoAjuste(l.ajuste)">
                    {{ dataBr(l.refazer) }} <span class="selo-ajuste">✎ Ajustada</span>
                    <span class="data-soc">SOC: {{ l.ajuste.data_soc ? dataBr(l.ajuste.data_soc) : 'sem data' }}</span>
                  </td>
                  <td v-else class="numero" :class="{ calculado: l.refazer_calculado }"
                      :title="l.refazer_calculado ? 'Calculado pelo sistema (o SOC não informou): conferir' : ''">
                    {{ dataBr(l.refazer) }}<span v-if="l.refazer_calculado" aria-hidden="true"> ✎</span>
                  </td>
                  <td>{{ mesPrevisto(l) }}</td>
                  <td>
                    <span class="pill" :class="SITUACOES[l.situacao].classe">{{ SITUACOES[l.situacao].icone }} {{ SITUACOES[l.situacao].rotulo }}</span>
                    <span v-if="l.realizado_em" class="fraco realizado">em {{ dataBr(l.realizado_em) }}</span>
                  </td>
                  <td class="numero">{{ l.ultimo_pedido ? dataBr(l.ultimo_pedido) : 'nunca realizado' }}</td>
                  <td class="numero">{{ l.periodicidade ? l.periodicidade + ' meses' : '—' }}</td>
                  <td>{{ l.cargo }}</td>
                  <td class="numero">{{ dataBr(l.admissao) }}</td>
                  <td class="numero">{{ l.cnpj_unidade }}</td>
                  <td v-if="AJUSTE_MANUAL && dados.pode_ajustar && (pode('convocacao', 'inclusao') || pode('convocacao', 'exclusao'))"><button v-if="l.situacao !== 'REALIZADO'" type="button" class="fantasma ajustar" @click="abrirAjuste(l)">Ajustar</button></td>
                </tr>
              </tbody>
            </table>
          </div>
          <button v-if="visiveis.length > limite" type="button" class="secundario mais" @click="limite += POR_PAGINA">
            Mostrar mais {{ Math.min(POR_PAGINA, visiveis.length - limite) }}
          </button>
        </FiltroTabela>
        <p class="nota-calc">
          <span class="pill roxo">✎ roxo</span> "Refazer em" calculado pelo sistema quando o SOC não informa
          (último resultado, último pedido ou admissão + periodicidade). Conferir no início.
          <span class="selo-ajuste">✎ Ajustada</span> Data ajustada pela equipe: vale só neste sistema (tela e exportação);
          o SOC continua com a data original, mostrada embaixo. O ajuste termina sozinho quando o SOC registrar um exame mais novo.
        </p>
      </section>

      <!-- Janela do ajuste -->
      <div v-if="ajustando" class="fundo-modal" @click.self="ajustando = null">
        <div class="modal cartao" role="dialog" aria-modal="true" aria-labelledby="titulo-ajuste">
          <h2 id="titulo-ajuste">Ajustar a data de "refazer em"</h2>
          <dl>
            <dt>Funcionário</dt><dd><b>{{ ajustando.funcionario }}</b></dd>
            <dt>Exame</dt><dd>{{ ajustando.exame }}</dd>
            <dt>Data no SOC</dt>
            <dd>
              <template v-if="ajustando.ajuste">{{ ajustando.ajuste.data_soc ? dataBr(ajustando.ajuste.data_soc) : 'sem data (o SOC não informou)' }}</template>
              <template v-else-if="ajustando.refazer_calculado">sem data (o SOC não informou); o sistema calculou {{ dataBr(ajustando.refazer) }}</template>
              <template v-else>{{ dataBr(ajustando.refazer) }}</template>
              <span class="fraco detalhe-soc">{{ ajustando.ultimo_pedido ? 'Último pedido em ' + dataBr(ajustando.ultimo_pedido) : 'Exame nunca realizado' }}<template v-if="ajustando.periodicidade"> · periodicidade {{ ajustando.periodicidade }} meses</template></span>
            </dd>
          </dl>
          <label>Nova data <input v-model="formAjuste.nova_data" type="date" required /></label>
          <label>Motivo (obrigatório)
            <select v-model="formAjuste.motivo" required>
              <option value="" disabled>Escolha o motivo</option>
              <option v-for="m in dados.motivos_ajuste" :key="m.valor" :value="m.valor">{{ m.rotulo }}</option>
            </select>
          </label>
          <label>Observação<template v-if="formAjuste.motivo === 'outro'"> (obrigatória no motivo "Outro")</template>
            <textarea v-model="formAjuste.observacao" rows="2" maxlength="2000" /></label>
          <p class="explica"><b>Como funciona o ajuste:</b> ele vale <b>só neste sistema</b> (tela, alertas e exportação). O SOC continua com a
            data original. O ajuste <b>termina sozinho</b> quando o SOC registrar um exame mais novo para o funcionário; aí volta a valer a data do SOC.</p>
          <p v-if="erroAjuste" class="erro" role="alert">{{ erroAjuste }}</p>
          <div class="acoes-modal">
            <button v-if="ajustando.ajuste && pode('convocacao', 'exclusao')" type="button" class="secundario" :disabled="salvandoAjuste" @click="desfazerAjuste">Desfazer ajuste</button>
            <span class="espaco"></span>
            <button type="button" class="secundario" @click="ajustando = null">Cancelar</button>
            <button v-if="pode('convocacao', 'inclusao')" type="button" class="primario" :disabled="salvandoAjuste || !formAjuste.nova_data || !formAjuste.motivo" @click="salvarAjuste">
              {{ salvandoAjuste ? 'Salvando…' : 'Salvar ajuste' }}</button>
          </div>
          <div v-if="historico.length" class="historico">
            <b>Histórico</b>
            <p v-for="h in historico" :key="h.id">
              {{ dataBr(h.em.slice(0, 10)) }} · {{ h.por }} · {{ h.data_soc ? dataBr(h.data_soc) : 'sem data' }} → {{ dataBr(h.nova_data) }} · {{ h.motivo }}
              <span v-if="h.encerrado_em" class="fraco">(encerrado: {{ h.motivo_encerramento }})</span>
            </p>
          </div>
        </div>
      </div>
    </template>
  </main>
</template>

<style scoped>
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.filtros { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.filtros label { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.filtros select { max-width: 320px; }
button.secundario { background: var(--superficie); color: var(--destaque); border-color: var(--destaque); font-weight: 600; }
.bloco { margin-top: 16px; }
.atualizando { opacity: .6; transition: opacity .2s; }
.kpi.destaque { background: var(--marca); border-color: var(--destaque); }
.kpi.destaque .rotulo, .kpi.destaque .nota { color: rgba(255, 255, 255, .8); }
.kpi.destaque .valor { color: #fff; }
.kpi.destaque .valor small { color: rgba(255, 255, 255, .85); }
.valor.vermelho { color: var(--st-ocioso); }
.barra { height: 6px; border-radius: 99px; background: var(--superficie-2); margin-top: 8px; overflow: hidden; }
.barra i { display: block; height: 100%; background: var(--st-ativo); border-radius: 99px; }
.duas { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); gap: 16px; }
@media (max-width: 1100px) { .duas { grid-template-columns: minmax(0, 1fr); } }
table.calendario { border-collapse: separate; border-spacing: 3px; font-size: 12px; }
table.calendario th { position: static; background: none; white-space: nowrap; padding: 2px 6px; border: 0; font-weight: 600; }
table.calendario th.centro { text-align: center; }
table.calendario td { text-align: center; border-radius: 5px; padding: 7px 4px; min-width: 46px; font-weight: 700; border: 0; }
.nota-pe { font-size: 12px; margin: 6px 0 0; }
.barra-tabela { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: flex-start; margin-bottom: 12px; }
.tabela-azul td { white-space: nowrap; font-size: 13px; }
th.mes { background: var(--apoio) !important; color: #04343b !important; }
td.calculado { color: var(--calc); font-weight: 700; }
td.forte { font-weight: 600; }
.pill { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; font-weight: 600; padding: 2px 9px; border-radius: 99px; white-space: nowrap; }
.pill.ok { background: var(--fundo-e5f5e5); color: var(--texto-087a08); }
.pill.at { background: var(--fundo-fff4d6); color: var(--texto-8a5c00); }
.pill.cr { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); }
.pill.cz { background: var(--superficie-2); color: var(--texto-2); }
.pill.roxo { background: var(--calc-fundo); color: var(--calc); }
.realizado { font-size: 12px; margin-left: 6px; }
.mais { margin-top: 12px; }
.nota-calc { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 12px; color: var(--texto-2); margin: 12px 0 0; }
.nota-exportar { font-size: 13px; }
.modal-varias { width: min(960px, 100%); max-height: 90vh; display: flex; flex-direction: column; gap: 12px; }
.topo-varias { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }
.topo-varias h2 { margin: 0; font-size: 18px; }
.topo-varias p { margin: 4px 0 0; font-size: 13px; }
.linha-varias { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.linha-varias input[type="search"] { flex: 1 1 260px; }
.lista-empresas { flex: 1 1 auto; min-height: 160px; height: 50vh; overflow: auto; border: 1px solid var(--grade); border-radius: 10px; padding: 8px;
  display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-auto-rows: max-content; gap: 4px 10px; }
@media (max-width: 700px) { .lista-empresas { grid-template-columns: 1fr; } }
.lista-empresas label { display: flex; align-items: center; gap: 8px; font-size: 13px; padding: 6px 8px; border-radius: 8px; cursor: pointer; }
.lista-empresas label:hover, .lista-empresas label.marcada { background: var(--superficie-2); }
.rodape-varias { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; font-size: 13px; border-top: 1px solid var(--grade); padding-top: 12px; }
.rodape-varias .espaco { flex: 1; }
td.ajustada { color: var(--texto-0b6b3a); font-weight: 700; }
.selo-ajuste { display: inline-block; background: var(--fundo-e3f6ec); color: var(--texto-0b6b3a); border: 1px solid var(--borda-a8dcc0); border-radius: 6px; padding: 0 6px; font-size: 11.5px; font-weight: 700; }
.data-soc { display: block; font-size: 11.5px; color: var(--texto-fraco); text-decoration: line-through; font-weight: 400; }
button.ajustar { padding: 2px 10px; font-size: 12px; }
.fundo-modal { position: fixed; inset: 0; background: rgba(10, 30, 50, .35); display: grid; place-items: center; z-index: 50; padding: 16px; }
.modal { width: min(480px, 100%); max-height: 90vh; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; }
.modal h2 { font-size: 17px; }
.modal dl { display: grid; grid-template-columns: 110px 1fr; gap: 4px 10px; margin: 0; font-size: 13px; }
.modal dt { color: var(--texto-2); } .modal dd { margin: 0; }
.modal label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; font-weight: 600; }
.modal .explica { background: var(--superficie-2); border-radius: 10px; padding: 9px 12px; font-size: 12.5px; color: var(--texto-2); margin: 0; }
.acoes-modal { display: flex; gap: 8px; align-items: center; }
.acoes-modal .espaco { flex: 1; }
.historico { border-top: 1px solid var(--grade); padding-top: 8px; font-size: 12.5px; color: var(--texto-2); }
.historico p { margin: 4px 0 0; }
.detalhe-soc { display: block; font-size: 12px; }
</style>
