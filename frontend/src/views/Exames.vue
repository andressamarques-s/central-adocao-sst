<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import VChart from 'vue-echarts'
import { api } from '../api.js'
import FiltroPeriodo from '../components/FiltroPeriodo.vue'
import Autocompletar from '../components/Autocompletar.vue'
import { corDaSerie, cores, FONTE, tooltipBase } from '../graficos.js'
import { periodoDaRota } from '../periodo.js'
import { pode, telaLiberada } from '../sessao.js'

const route = useRoute()
const router = useRouter()

const periodo = computed(() => periodoDaRota(route.query))
const empresa = computed(() => route.query.empresa || '')
const unidade = computed(() => route.query.unidade || '')
const empresas = ref([])
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')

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
    dados.value = await api.exames({ ...periodo.value, empresa: empresa.value, unidade: unidade.value })
  } catch (e) {
    erro.value = e.message
  } finally {
    carregando.value = false
  }
}
watch([periodo, empresa, unidade], carregar, { immediate: true })

// Agrupamento da tabela de parecer: o nível abaixo do filtro escolhido
const agrupar = ref('empresa')
watch([empresa, unidade], () => { agrupar.value = unidade.value ? 'setor' : empresa.value ? 'unidade' : 'empresa' }, { immediate: true })
const AGRUPAMENTOS = { empresa: 'Empresa', unidade: 'Unidade', setor: 'Setor' }

function mudar(campos) {
  router.replace({ query: { ...route.query, ...campos } })
}

// Aberta pelo cartão da empresa/unidade (Adoção → Empresa → Exames): botão de voltar, com o período atual.
// history.state.back é a rota anterior guardada pelo vue-router (continua lá depois dos router.replace dos filtros).
const voltar = computed(() => {
  void route.fullPath  // relê o histórico a cada navegação (ex.: clicar em Exames no menu estando nesta tela)
  const origem = window.history.state?.back || ''
  if (!origem.startsWith('/empresa/') || !telaLiberada('adocao')) return null
  const anterior = router.resolve(origem)
  return {
    para: { path: anterior.path, query: { ...anterior.query, inicio: periodo.value.inicio, fim: periodo.value.fim } },
    rotulo: anterior.path.includes('/unidade/') ? '← Voltar à unidade' : '← Voltar à empresa',
  }
})

const ind = computed(() => dados.value?.indicadores)
const pct = (v) => (v === null || v === undefined ? '—' : `${v.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`)
const maxTop = computed(() => Math.max(1, ...(dados.value?.top_exames || []).map((e) => e.qtd)))

// Atendimentos por mês e tipo: barras empilhadas, cores fixas por tipo
const TIPOS = [['Periódico', '#00558C'], ['Admissional', '#00B5CC'], ['Demissional', '#eb6834'], ['Outros', '#b9c6d3']]
const opcaoTipos = computed(() => {
  const c = cores()
  const meses = dados.value?.por_mes || []
  return {
    aria: { enabled: true },
    textStyle: { fontFamily: FONTE },
    grid: { left: 4, right: 8, top: 30, bottom: 4, containLabel: true },
    legend: { top: 0, left: 0, icon: 'roundRect', itemWidth: 12, itemHeight: 12, textStyle: { color: c.texto2, fontSize: 12 } },
    tooltip: { ...tooltipBase(c), trigger: 'axis', axisPointer: { type: 'shadow', shadowStyle: { color: c.grade, opacity: 0.4 } } },
    xAxis: { type: 'category', data: meses.map((m) => m.rotulo), axisLabel: { color: c.fraco, fontSize: 11 },
      axisLine: { lineStyle: { color: c.eixo } }, axisTick: { show: false } },
    yAxis: { type: 'value', minInterval: 1, axisLabel: { color: c.fraco, fontSize: 11 }, splitLine: { lineStyle: { color: c.grade } } },
    series: TIPOS.map(([tipo, cor]) => ({
      name: tipo, type: 'bar', stack: 'tipos', barMaxWidth: 22,
      itemStyle: { color: corDaSerie(cor), borderColor: c.superficie, borderWidth: 1 },
      data: meses.map((m) => m[tipo]),
    })),
  }
})

// Tipos de exame (do atendimento) mais realizados: uma série só, barras horizontais
const opcaoPorTipo = computed(() => {
  const c = cores()
  const tipos = [...(dados.value?.por_tipo || [])].reverse() // o maior fica em cima
  return {
    aria: { enabled: true },
    textStyle: { fontFamily: FONTE },
    grid: { left: 4, right: 48, top: 4, bottom: 4, containLabel: true },
    tooltip: { ...tooltipBase(c), trigger: 'item', formatter: (p) => `${p.name}<br/><b>${p.value.toLocaleString('pt-BR')}</b> atendimentos` },
    xAxis: { type: 'value', show: false },
    yAxis: { type: 'category', data: tipos.map((t) => t.tipo), axisLabel: { color: c.texto2, fontSize: 12 },
      axisLine: { show: false }, axisTick: { show: false } },
    series: [{
      type: 'bar', barMaxWidth: 18, itemStyle: { color: c.serie1, borderRadius: [0, 4, 4, 0] },
      label: { show: true, position: 'right', color: c.texto2, fontSize: 12, formatter: (p) => p.value.toLocaleString('pt-BR') },
      data: tipos.map((t) => t.qtd),
    }],
  }
})

const PARECERES = ['Apto', 'Apto com restrições', 'Inapto', 'Pendente', 'Exame não realizado']
function situacaoGrupo(s) {
  const problemas = (s['Apto com restrições'] + s.Inapto) / (s.lancados || 1)
  if (problemas >= 0.08) return { rotulo: 'crítico', icone: '■', classe: 'cr' }
  if (problemas >= 0.03) return { rotulo: 'atenção', icone: '▲', classe: 'at' }
  return { rotulo: 'normal', icone: '●', classe: 'ok' }
}

// Atendimentos com pendência: filtro pelo tipo de pendência (vazio = todas)
const filtroPendencia = ref('')
watch(dados, () => { filtroPendencia.value = '' })
const pendenciasVisiveis = computed(() => (dados.value?.pendencias.linhas || [])
  .filter((p) => !filtroPendencia.value || p.pendencia === filtroPendencia.value))
const totalDoFiltro = computed(() => (filtroPendencia.value
  ? dados.value?.pendencias.resumo.find((r) => r.pendencia === filtroPendencia.value)?.qtd || 0
  : dados.value?.pendencias.total || 0))
const CLASSE_PENDENCIA = {
  'ASO anexado, parecer não lançado': 'at',
  'ASO anexado com tipo errado': 'at',
  'Provável ASO com tipo errado': 'at',
  'Sem ASO anexado': 'cr',
  'Ficha aberta sem exame realizado': 'neutro',
}
const urlExcelPendencias = computed(() => api.urlPendenciasExcel({ ...periodo.value, empresa: empresa.value, unidade: unidade.value, pendencia: filtroPendencia.value }))
const dataBr = (iso) => iso.split('-').reverse().join('/')
const colunasRanking = computed(() => [
  { rotulo: AGRUPAMENTOS[agrupar.value], valor: (g) => [g.nome, g.detalhe] },
  { rotulo: 'Situação', valor: (g) => (g.lancados ? situacaoGrupo(g).rotulo : '') },
  { rotulo: 'Exames', valor: (g) => g.exames, tipo: 'num' },
  { rotulo: 'Atendimentos', valor: (g) => g.atendimentos, tipo: 'num' },
  { rotulo: 'Apto', valor: (g) => g['Apto'], tipo: 'num' },
  { rotulo: 'Apto com restrições', valor: (g) => g['Apto com restrições'], tipo: 'num' },
  { rotulo: 'Inapto', valor: (g) => g['Inapto'], tipo: 'num' },
  { rotulo: 'Pendente', valor: (g) => g['Pendente'], tipo: 'num' },
  { rotulo: 'Exame não realizado', valor: (g) => g['Exame não realizado'], tipo: 'num' },
  { rotulo: 'ASO com tipo errado', valor: (g) => g.tipo_errado, tipo: 'num' },
])
const colunasPendencias = computed(() => [
  { rotulo: 'Funcionário', valor: (p) => [p.funcionario, p.codigo, ...(empresa.value ? [] : [p.empresa])] },
  { rotulo: 'Unidade · setor', valor: (p) => [p.unidade, p.setor] },
  { rotulo: 'Atendimento', valor: (p) => p.data_ficha, tipo: 'data' },
  { rotulo: 'Tipo de atendimento', valor: (p) => p.tipo },
  { rotulo: 'Ficha (SOC)', valor: (p) => p.ficha },
  { rotulo: 'Pendência', valor: (p) => p.pendencia, lista: true },
])
</script>

<template>
  <main class="pagina">
    <router-link v-if="voltar" :to="voltar.para" class="voltar">{{ voltar.rotulo }}</router-link>

    <div class="cabecalho">
      <div>
        <h1>Exames</h1>
        <p class="subtitulo">Atendimentos ocupacionais, exames realizados e pareceres de ASO.</p>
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
      <button type="button" class="fantasma" aria-label="Ver a empresa inteira" @click="mudar({ unidade: undefined })">✕ ver a empresa inteira</button>
    </p>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !dados" class="fraco">Carregando…</p>

    <template v-if="dados">
      <section class="grade-kpi" :class="{ atualizando: carregando }">
        <div class="cartao kpi">
          <div class="rotulo">Atendimentos</div>
          <div class="valor">{{ ind.atendimentos.toLocaleString('pt-BR') }}</div>
          <div class="nota">fichas no período</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Exames realizados</div>
          <div class="valor">{{ ind.exames.toLocaleString('pt-BR') }}</div>
          <div class="nota">clínicos e complementares</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">ASO aptos</div>
          <div class="valor">{{ pct(ind.aptos_pct) }}</div>
          <div class="nota">de {{ ind.lancados.toLocaleString('pt-BR') }} atendimentos com parecer lançado</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Parecer pendente</div>
          <div class="valor">{{ ind.pendentes.toLocaleString('pt-BR') }}</div>
          <div class="nota">exame feito, sem parecer no SOC · {{ ind.nao_realizados.toLocaleString('pt-BR') }} fichas sem exame realizado</div>
        </div>
        <div v-if="ind.exigidos !== null" class="cartao kpi">
          <div class="rotulo">Exames em dia</div>
          <div class="valor">{{ pct(ind.em_dia_pct) }}</div>
          <div class="barra" v-if="ind.em_dia_pct !== null"><i :style="{ width: ind.em_dia_pct + '%' }"></i></div>
          <div class="nota">
            <template v-if="ind.exigidos">{{ ind.vencidos.toLocaleString('pt-BR') }} vencidos de {{ ind.exigidos.toLocaleString('pt-BR') }} exigidos ·
              <router-link v-if="telaLiberada('convocacao')" :to="{ path: '/convocacao', query: empresa ? { empresa } : {} }">ver convocação</router-link></template>
            <template v-else>convocação ainda não sincronizada</template>
          </div>
        </div>
      </section>

      <section class="cartao bloco" :class="{ atualizando: carregando }">
        <h2>Atendimentos por mês e tipo</h2>
        <p class="subtitulo">Admissional, periódico, demissional e outros (retorno ao trabalho, mudança de função…).</p>
        <v-chart class="grafico" :option="opcaoTipos" autoresize />
      </section>

      <div class="duas bloco" :class="{ atualizando: carregando }">
        <section class="cartao">
          <h2>Tipos de exame mais realizados</h2>
          <p class="subtitulo">Atendimentos no período por tipo de exame.</p>
          <v-chart class="grafico-tipos" :option="opcaoPorTipo" autoresize />
        </section>
        <section class="cartao">
          <h2>Exames mais realizados</h2>
          <p class="subtitulo">Os 8 mais feitos no período.</p>
          <ul class="top">
            <li v-for="e in dados.top_exames" :key="e.exame">
              <div class="texto"><span :title="e.exame">{{ e.exame }}</span><div class="trilho"><i :style="{ width: (e.qtd / maxTop * 100) + '%' }"></i></div></div>
              <span class="numero qtd">{{ e.qtd.toLocaleString('pt-BR') }}</span>
            </li>
          </ul>
        </section>
      </div>

      <section class="cartao bloco" :class="{ atualizando: carregando }">
        <div class="barra-tabela">
          <div>
            <h2>Quem mais realizou exames · parecer do ASO</h2>
            <p class="subtitulo">
              Atendimentos: <template v-for="(p, i) in dados.pareceres" :key="p.parecer">{{ i ? ' · ' : '' }}{{ p.parecer }}: <b>{{ p.qtd.toLocaleString('pt-BR') }}</b></template>.
              Ordenado por exames realizados.
            </p>
          </div>
          <div class="agrupar" role="group" aria-label="Agrupar por">
            <span class="fraco">Agrupar por</span>
            <button v-for="(rotulo, chave) in AGRUPAMENTOS" :key="chave" type="button" :class="{ ativo: agrupar === chave }"
                    :aria-pressed="agrupar === chave" @click="agrupar = chave">{{ rotulo }}</button>
          </div>
        </div>
        <FiltroTabela :linhas="dados.ranking[agrupar]" :colunas="colunasRanking" :key="agrupar" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem alta">
            <table class="tabela-azul">
              <thead>
                <tr>
                  <th>{{ AGRUPAMENTOS[agrupar] }}</th><th class="num">Exames</th><th class="num">Atendimentos</th>
                  <th v-for="p in PARECERES" :key="p" class="num">{{ p }}</th><th class="num">ASO com tipo errado</th><th>Situação</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="g in visiveis" :key="g.nome + g.detalhe">
                  <td>{{ g.nome }}<span v-if="g.detalhe && !empresa" class="fraco detalhe">{{ g.detalhe }}</span></td>
                  <td class="num numero forte">{{ g.exames.toLocaleString('pt-BR') }}</td>
                  <td class="num numero">{{ g.atendimentos.toLocaleString('pt-BR') }}</td>
                  <td v-for="p in PARECERES" :key="p" class="num numero">{{ g[p].toLocaleString('pt-BR') }}</td>
                  <td class="num numero" :class="{ alerta: g.tipo_errado }">{{ g.tipo_errado.toLocaleString('pt-BR') }}</td>
                  <td><span v-if="g.lancados" class="pill" :class="situacaoGrupo(g).classe">{{ situacaoGrupo(g).icone }} {{ situacaoGrupo(g).rotulo }}</span></td>
                </tr>
                <tr v-if="!dados.ranking[agrupar].length"><td colspan="11" class="fraco">Nenhum atendimento no período.</td></tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
        <dl class="legenda-tabela">
          <div><dt>Exames</dt><dd>cada exame feito (clínico, audiometria, hemograma…). Um atendimento costuma ter vários.</dd></div>
          <div><dt>Atendimentos</dt><dd>fichas clínicas abertas no período, de todos os tipos. O parecer do ASO é dado por atendimento.</dd></div>
          <div><dt>Quais geram pendência</dt><dd>só as fichas admissional, periódico, retorno ao trabalho, mudança de função e demissional. As demais, inclusive monitoração pontual, continuam em Atendimentos, mas não entram em Pendente nem em Exame não realizado; por isso as colunas de parecer podem não somar o total de Atendimentos.</dd></div>
          <div><dt>Apto · Apto com restrições · Inapto</dt><dd>parecer lançado no SOC para o atendimento.</dd></div>
          <div><dt>Pendente</dt><dd>o exame foi feito, mas o parecer ainda não foi lançado no SOC.</dd></div>
          <div><dt>Exame não realizado</dt><dd>a ficha foi aberta, mas nenhum exame tem data de realização.</dd></div>
          <div><dt>ASO com tipo errado</dt><dd>parte dos Pendentes: o ASO foi anexado no SOCGED como Ficha Clínica, Pedido de Exame ou outro tipo (identificado pelo nome do arquivo).</dd></div>
          <div><dt>Situação</dt><dd>Atenção a partir de 3% dos pareceres lançados com restrição ou inaptidão; Crítico a partir de 8%.</dd></div>
          <div><dt>Unidade e setor</dt><dd>os atuais do funcionário.</dd></div>
        </dl>
      </section>

      <section v-if="dados.pendencias.total" class="cartao bloco" :class="{ atualizando: carregando }">
        <div class="topo-pendencias">
          <h2>Atendimentos com pendência</h2>
          <a v-if="pode('exames', 'exportar')" class="botao-excel" :href="urlExcelPendencias" download
             :title="filtroPendencia ? 'Exporta só: ' + filtroPendencia : 'Exporta todos os atendimentos com pendência do filtro'">
            Exportar Excel ({{ (filtroPendencia ? (dados.pendencias.resumo.find((r) => r.pendencia === filtroPendencia)?.qtd || 0) : dados.pendencias.total).toLocaleString('pt-BR') }})</a>
        </div>
        <p class="subtitulo">Fichas ocupacionais com parecer pendente ou exame não realizado, com o que foi anexado no SOCGED da ficha. Primeiro o que dá para resolver no SOC.</p>
        <div class="agrupar filtro-pendencia" role="group" aria-label="Filtrar por pendência">
          <button type="button" :class="{ ativo: !filtroPendencia }" :aria-pressed="!filtroPendencia" @click="filtroPendencia = ''">
            Todas · {{ dados.pendencias.total.toLocaleString('pt-BR') }}</button>
          <button v-for="r in dados.pendencias.resumo" :key="r.pendencia" type="button" :class="{ ativo: filtroPendencia === r.pendencia }"
                  :aria-pressed="filtroPendencia === r.pendencia" @click="filtroPendencia = r.pendencia">
            {{ r.pendencia }} · {{ r.qtd.toLocaleString('pt-BR') }}</button>
        </div>
        <FiltroTabela :linhas="pendenciasVisiveis" :colunas="colunasPendencias" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem alta">
            <table class="tabela-azul">
              <thead>
                <tr><th>Funcionário</th><th>Unidade · setor</th><th>Atendimento</th><th>Ficha (SOC)</th><th>Pendência</th></tr>
              </thead>
              <tbody>
                <tr v-for="p in visiveis" :key="p.ficha">
                  <td>{{ p.funcionario }}<span class="fraco detalhe">cód. {{ p.codigo }}<template v-if="!empresa"> · {{ p.empresa }}</template></span></td>
                  <td>{{ p.unidade || '—' }}<span class="fraco detalhe">{{ p.setor }}</span></td>
                  <td class="numero">{{ dataBr(p.data_ficha) }}<span class="fraco detalhe">{{ p.tipo }}</span></td>
                  <td class="numero">{{ p.ficha }}</td>
                  <td><span class="pill" :class="CLASSE_PENDENCIA[p.pendencia]">{{ p.pendencia }}</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
        <p v-if="pendenciasVisiveis.length < totalDoFiltro" class="fraco legenda">
          Mostrando {{ pendenciasVisiveis.length.toLocaleString('pt-BR') }} de {{ totalDoFiltro.toLocaleString('pt-BR') }}
          (a tela traz os primeiros de cada tipo). O Excel traz todos os {{ totalDoFiltro.toLocaleString('pt-BR') }}.</p>
        <dl class="legenda-tabela">
          <div><dt>ASO anexado, parecer não lançado</dt><dd>há ASO no SOCGED da ficha; falta lançar o parecer no atendimento.</dd></div>
          <div><dt>ASO anexado com tipo errado</dt><dd>arquivo com "ASO" no nome anexado como outro tipo; corrigir o tipo do SOCGED e lançar o parecer.</dd></div>
          <div><dt>Provável ASO com tipo errado</dt><dd>há um arquivo que não é ficha clínica, pedido de exame nem termo de aceite (ex.: só com o nome do funcionário); conferir se é o ASO.</dd></div>
          <div><dt>Sem ASO anexado</dt><dd>nada além de ficha clínica, pedido ou termo de aceite; cobrar o ASO da clínica.</dd></div>
          <div><dt>Ficha aberta sem exame realizado</dt><dd>conferir se o funcionário compareceu ou se a ficha deve ser excluída.</dd></div>
        </dl>
      </section>
    </template>
  </main>
</template>

<style scoped>
.voltar { display: inline-block; margin-bottom: 12px; font-size: 13px; }
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.filtros { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
.filtros label { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.filtros select { max-width: 300px; }
.bloco { margin-top: 16px; }
.atualizando { opacity: .6; transition: opacity .2s; }
.barra { height: 6px; border-radius: 99px; background: var(--superficie-2); margin-top: 8px; overflow: hidden; }
.barra i { display: block; height: 100%; background: var(--st-ativo); border-radius: 99px; }
.duas { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr); gap: 16px; }
@media (max-width: 1100px) { .duas { grid-template-columns: 1fr; } }
.grafico { height: 280px; width: 100%; }
.grafico-tipos { height: 240px; width: 100%; }
.filtro-unidade { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: -6px 0 14px; font-size: 13px; }
.filtro-unidade button { padding: 2px 8px; font-size: 12px; }
.barra-tabela { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: flex-start; margin-bottom: 8px; }
.agrupar { display: flex; align-items: center; gap: 4px; font-size: 13px; }
.agrupar button { padding: 5px 12px; font-size: 13px; background: var(--superficie); }
.agrupar button.ativo { background: var(--marca); border-color: var(--destaque); color: #fff; font-weight: 600; }
.detalhe { display: block; font-size: 12px; }
td.forte { font-weight: 700; }
td.alerta { color: var(--texto-8a5c00); font-weight: 600; }
.top { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.top li { display: grid; grid-template-columns: minmax(0, 1fr) 56px; gap: 8px; align-items: end; font-size: 13px; }
.top .texto { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.top .texto span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.trilho { height: 7px; background: var(--superficie-2); border-radius: 99px; overflow: hidden; }
.trilho i { display: block; height: 100%; background: var(--marca); border-radius: 99px; }
.qtd { text-align: right; color: var(--texto-2); }
.num { text-align: right; }
.pill { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; font-weight: 600; padding: 2px 9px; border-radius: 99px; white-space: nowrap; }
.pill.ok { background: var(--fundo-e5f5e5); color: var(--texto-087a08); }
.pill.at { background: var(--fundo-fff4d6); color: var(--texto-8a5c00); }
.pill.cr { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); }
.legenda { font-size: 12px; margin: 10px 0 0; }
.pill.neutro { background: var(--superficie-2); color: var(--texto-2); }
.filtro-pendencia { flex-wrap: wrap; margin-bottom: 10px; }
.topo-pendencias { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.botao-excel { display: inline-block; border: 1px solid #0a7a3b; color: #fff; background: #0a8a3c; border-radius: 8px; padding: 6px 14px; font-size: 14px; font-weight: 600; text-decoration: none; }
.botao-excel:hover { background: #087a34; }
.legenda-tabela { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 6px 20px;
  margin: 12px 0 0; padding-top: 10px; border-top: 1px solid var(--borda); font-size: 12px; color: var(--texto-2); }
.legenda-tabela dt { display: inline; font-weight: 600; color: var(--texto); }
.legenda-tabela dt::after { content: ': '; }
.legenda-tabela dd { display: inline; margin: 0; }
</style>
