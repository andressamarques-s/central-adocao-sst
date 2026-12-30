<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import FiltroPeriodo from '../components/FiltroPeriodo.vue'
import Autocompletar from '../components/Autocompletar.vue'
import GraficoBarras from '../components/GraficoBarras.vue'
import { dataBr, periodoDaRota } from '../periodo.js'
import { telaLiberada } from '../sessao.js'

const route = useRoute()
const router = useRouter()

const COR = { azul: '#00558C', apoio: '#00B5CC', ok: '#0ca30c', atencao: '#fab219', critico: '#d03b3b', cinza: '#b9c6d3', claro: '#b9cadb' }
const ESTADOS = [
  ['EM DIA', 'Em dia', COR.ok],
  ['A VENCER', 'Vence em 30 dias', COR.atencao],
  ['VENCIDO', 'Troca vencida', COR.critico],
  ['SEM DATA', 'Sem data de troca', COR.cinza],
]
const POR_PAGINA = 50

const periodo = computed(() => periodoDaRota(route.query))
const empresas = ref([])
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')
const limite = ref(POR_PAGINA)

// Sem empresa escolhida = todas as do usuário
const empresa = computed(() => route.query.empresa || '')
const unidade = computed(() => route.query.unidade || '')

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
    dados.value = await api.epi({ ...periodo.value, empresa: empresa.value, unidade: unidade.value })
    limite.value = POR_PAGINA
  } catch (e) {
    erro.value = e.message === 'Erro 404' ? 'Empresa ou unidade não encontrada, ou sem acesso para o seu usuário.' : e.message
  } finally {
    carregando.value = false
  }
}
watch([empresa, unidade, periodo], carregar, { immediate: true })

function mudar(campos) {
  router.replace({ query: { ...route.query, ...campos } })
}

const ind = computed(() => dados.value?.indicadores)
// Com várias empresas, auditoria e EPIs em uso agrupam por empresa
const porEmpresa = computed(() => dados.value?.agrupamento === 'empresa')
const rotuloGrupo = computed(() => (porEmpresa.value ? 'Empresa' : 'Unidade'))
const aud = computed(() => dados.value?.auditoria)
const pct = (v) => (v === null || v === undefined ? '—' : `${Math.round(v)}%`)
const num = (v) => (v ?? 0).toLocaleString('pt-BR')
const daEmpresa = () => (porEmpresa.value ? [{ rotulo: 'Empresa', valor: (l) => l.empresa }] : [])
const colunasAuditoria = computed(() => [
  { rotulo: rotuloGrupo.value, valor: (u) => u.unidade },
  { rotulo: 'Entregas', valor: (u) => u.entregues, tipo: 'num', semBusca: true },
  { rotulo: 'Assinadas', valor: (u) => u.assinadas, tipo: 'num', semBusca: true },
  { rotulo: 'Sem assinatura', valor: (u) => u.pendentes, tipo: 'num', semBusca: true },
  { rotulo: '% assinadas', valor: (u) => (u.assinadas_pct == null ? null : Math.round(u.assinadas_pct)), tipo: 'num', semBusca: true },
])
const colunasPendencias = computed(() => [
  { rotulo: 'Funcionário', valor: (p) => p.funcionario || 'Não informado pelo SOC' }, ...daEmpresa(),
  { rotulo: 'Unidade', valor: (p) => p.unidade }, { rotulo: 'Setor', valor: (p) => p.setor }, { rotulo: 'Cargo', valor: (p) => p.cargo },
  { rotulo: 'EPI', valor: (p) => p.epi }, { rotulo: 'Qtd.', valor: (p) => p.quantidade, tipo: 'num', semBusca: true }, { rotulo: 'Entrega', valor: (p) => p.data_entrega, tipo: 'data' },
])
const colunasEstoque = computed(() => [
  ...daEmpresa(), { rotulo: 'Unidade', valor: (s) => s.unidade }, { rotulo: 'Item', valor: (s) => s.item },
  { rotulo: 'CA', valor: (s) => s.ca }, { rotulo: 'Tamanho', titulo: 'Tam.', valor: (s) => s.tamanho },
  { rotulo: 'Saldo', valor: (s) => s.saldo, tipo: 'num', semBusca: true }, { rotulo: 'Mínimo', valor: (s) => s.minimo, tipo: 'num', semBusca: true },
  { rotulo: 'Falta', valor: (s) => s.falta, tipo: 'num', semBusca: true },
])
const meses = computed(() => (dados.value?.por_mes || []).map((m) => m.rotulo))
const barraAuditoria = computed(() => {
  const a = aud.value
  if (!a?.entregues) return []
  return [['assinadas', a.assinadas, COR.ok], ['pendentes', a.pendentes, COR.critico]]
    .map(([chave, v, cor]) => ({ chave, largura: (v / a.entregues) * 100, cor }))
})
function classeConformidade(p) {
  if (p >= 95) return 'ok'
  if (p >= 80) return 'at'
  return 'cr'
}
</script>

<template>
  <main class="pagina">
    <router-link v-if="unidade && telaLiberada('adocao')" :to="{ path: `/empresa/${empresa}/unidade/${unidade}`, query: { inicio: periodo.inicio, fim: periodo.fim } }" class="voltar">← Voltar à unidade</router-link>
    <router-link v-else-if="route.query.empresa && telaLiberada('adocao')" :to="{ path: `/empresa/${empresa}`, query: { inicio: periodo.inicio, fim: periodo.fim } }" class="voltar">← Voltar à empresa</router-link>

    <div class="cabecalho">
      <div>
        <h1>EPI</h1>
        <p class="subtitulo">Entregas, trocas, estoque e auditoria da assinatura das entregas.</p>
      </div>
      <div class="filtros">
        <label>
          <span class="fraco">Empresa</span>
          <Autocompletar :model-value="empresa" :opcoes="empresas" vazio="Todas" rotulo="Empresa"
            @update:model-value="v => mudar({ empresa: v || undefined, unidade: undefined })" />
        </label>
        <FiltroPeriodo :inicio="periodo.inicio" :fim="periodo.fim" @mudar="mudar" />
      </div>
    </div>
    <p v-if="dados?.filtro?.unidade" class="filtro-unidade">
      Unidade: <b>{{ dados.filtro.unidade.nome }}</b>
      <button type="button" class="fantasma" @click="mudar({ unidade: undefined })">✕ ver a empresa inteira</button>
    </p>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !dados" class="fraco">Carregando…</p>

    <template v-if="dados">
      <!-- Auditoria (destaque no topo): EPIs entregues × EPIs assinados na biometria -->
      <section class="cartao auditoria" :class="{ atualizando: carregando }">
        <div class="aud-topo">
          <div class="aud-numero">
            <span class="rotulo">Auditoria de assinatura das entregas</span>
            <span class="grande" :class="aud.entregues ? classeConformidade(aud.assinadas_pct) : ''">{{ pct(aud.assinadas_pct) }}</span>
            <span class="fraco">das entregas do período foram assinadas ({{ num(aud.assinadas) }} de {{ num(aud.entregues) }})</span>
          </div>
          <div class="aud-partes">
            <div><i :style="{ background: COR.azul }"></i><b>{{ num(aud.entregues) }}</b><span>entregas de EPI</span></div>
            <div><i :style="{ background: COR.ok }"></i><b>{{ num(aud.assinadas) }}</b><span>assinadas na biometria</span></div>
            <div><i :style="{ background: COR.critico }"></i><b>{{ num(aud.pendentes) }}</b><span>sem assinatura</span></div>
          </div>
        </div>
        <div v-if="aud.entregues" class="aud-barra" role="img" :aria-label="`${num(aud.assinadas)} assinadas e ${num(aud.pendentes)} sem assinatura`">
          <i v-for="p in barraAuditoria" :key="p.chave" :style="{ width: p.largura + '%', background: p.cor }"></i>
        </div>
        <p class="fraco nota">Conta entregas (uma entrega pode ter mais de uma unidade do EPI). Assinada = tem data de assinatura biométrica no SOC.</p>

        <FiltroTabela :linhas="aud.por_unidade" :colunas="colunasAuditoria" v-slot="{ linhas: visiveis }">
          <div v-if="aud.por_unidade.length" class="tabela-rolagem alta">
            <table class="tabela-azul">
              <thead><tr><th>{{ rotuloGrupo }}</th><th class="num">Entregas</th><th class="num">Assinadas</th><th class="num">Sem assinatura</th><th class="num">% assinadas</th></tr></thead>
              <tbody>
                <tr v-for="u in visiveis" :key="u.unidade">
                  <td>{{ u.unidade }}</td>
                  <td class="num numero">{{ num(u.entregues) }}</td>
                  <td class="num numero">{{ num(u.assinadas) }}</td>
                  <td class="num numero" :class="{ vermelho: u.pendentes }">{{ num(u.pendentes) }}</td>
                  <td class="num"><span class="pill" :class="classeConformidade(u.assinadas_pct)">{{ pct(u.assinadas_pct) }}</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>

        <details v-if="aud.pendencias_total" class="pendencias">
          <summary>Ver as {{ num(aud.pendencias_total) }} entregas sem assinatura</summary>
          <FiltroTabela :linhas="aud.pendencias" :colunas="colunasPendencias" v-slot="{ linhas: visiveis }">
            <div class="tabela-rolagem">
              <table>
                <thead><tr><th>Funcionário</th><th v-if="porEmpresa">Empresa</th><th>Unidade</th><th>Setor</th><th>Cargo</th><th>EPI</th><th class="num">Qtd.</th><th>Entrega</th></tr></thead>
                <tbody>
                  <tr v-for="(p, i) in visiveis.slice(0, limite)" :key="i">
                    <td class="forte">{{ p.funcionario || 'Não informado pelo SOC' }}</td><td v-if="porEmpresa">{{ p.empresa }}</td><td>{{ p.unidade }}</td><td>{{ p.setor }}</td>
                    <td>{{ p.cargo }}</td><td>{{ p.epi }}</td>
                    <td class="num numero">{{ p.quantidade }}</td><td class="numero">{{ dataBr(p.data_entrega) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <button v-if="visiveis.length > limite" type="button" class="mais" @click="limite += POR_PAGINA">Mostrar mais</button>
          </FiltroTabela>
          <p v-if="aud.pendencias_total > aud.pendencias.length" class="fraco nota">Mostrando as {{ aud.pendencias.length }} mais recentes.</p>
        </details>
      </section>

      <section class="grade-kpi bloco" :class="{ atualizando: carregando }">
        <div class="cartao kpi"><div class="rotulo">EPIs entregues</div><div class="valor">{{ num(ind.entregues) }}</div><div class="nota">{{ num(ind.entregas) }} entregas no período</div></div>
        <div class="cartao kpi"><div class="rotulo">EPIs em uso</div><div class="valor">{{ num(ind.em_uso) }}</div><div class="nota">última entrega de cada funcionário ativo</div></div>
        <div class="cartao kpi"><div class="rotulo">Reposição vencidas</div><div class="valor vermelho">{{ num(ind.vencidos_em_uso) }}</div><div class="nota">EPIs em uso com a data de reposição passada</div></div>
        <div class="cartao kpi"><div class="rotulo">Vencem em 30 dias</div><div class="valor">{{ num(ind.a_vencer_30) }}</div><div class="nota">EPIs em uso</div></div>
      </section>

      <div class="duas bloco" :class="{ atualizando: carregando }">
        <section class="cartao">
          <h2>Quantidades de EPIs entregues</h2>
          <p class="subtitulo">Por mês, em unidades de EPI.</p>
          <GraficoBarras :categorias="meses" :series="[{ nome: 'Entregues', cor: COR.azul, valores: dados.por_mes.map((m) => m.entregues) }]" unidade="EPIs" />
        </section>
        <section class="cartao">
          <h2>EPIs mais entregues</h2>
          <p class="subtitulo">Os 10 com mais unidades no período.</p>
          <GraficoBarras horizontal rotulos :altura="300" :categorias="dados.top_epis.map((e) => e.epi)"
                         :series="[{ nome: 'Entregues', cor: COR.azul, valores: dados.top_epis.map((e) => e.qtd) }]" unidade="EPIs" />
        </section>
      </div>

      <section class="cartao bloco" :class="{ atualizando: carregando }">
        <h2>Quantidades de EPIs entregues × vencidos</h2>
        <p class="subtitulo">Vencidos = EPIs cuja data de reposição caiu no mês e que não foram trocados até essa data.</p>
        <GraficoBarras :categorias="meses" unidade="EPIs"
                       :series="[{ nome: 'Entregues', cor: COR.azul, valores: dados.por_mes.map((m) => m.entregues) },
                                 { nome: 'Vencidos', cor: COR.critico, valores: dados.por_mes.map((m) => m.vencidos) }]" />
      </section>

      <div class="duas bloco" :class="{ atualizando: carregando }">
        <section class="cartao">
          <h2>EPIs em uso por {{ rotuloGrupo.toLowerCase() }}</h2>
          <p class="subtitulo">Situação da troca hoje. As 15 {{ porEmpresa ? 'empresas' : 'unidades' }} com mais EPIs em uso.</p>
          <GraficoBarras horizontal empilhado :altura="Math.max(130, dados.em_uso.por_unidade.length * 34 + 70)"
                         :categorias="dados.em_uso.por_unidade.map((u) => u.unidade)" unidade="EPIs"
                         :series="ESTADOS.map(([chave, nome, cor]) => ({ nome, cor, valores: dados.em_uso.por_unidade.map((u) => u[chave]) }))" />
        </section>
        <section class="cartao">
          <h2>EPIs em uso</h2>
          <p class="subtitulo">
            <template v-for="([chave, nome, cor], i) in ESTADOS" :key="chave">{{ i ? ' · ' : '' }}<span class="ponto" :style="{ background: cor }"></span>{{ nome }}: <b>{{ num(dados.em_uso.estados[chave]) }}</b></template>
          </p>
          <GraficoBarras horizontal rotulos :altura="260" :categorias="dados.em_uso.top_epis.map((e) => e.epi)"
                         :series="[{ nome: 'Em uso', cor: COR.azul, valores: dados.em_uso.top_epis.map((e) => e.qtd) }]" unidade="em uso" />
        </section>
      </div>

      <section class="cartao bloco" :class="{ atualizando: carregando }">
        <h2>Gestão de estoque e alerta de mínimo</h2>
        <template v-if="dados.estoque.usa_estoque">
          <div class="estoque-kpis">
            <div><b>{{ num(dados.estoque.itens) }}</b><span>itens no estoque</span></div>
            <div><b>{{ num(dados.estoque.com_minimo) }}</b><span>com estoque mínimo definido</span></div>
            <div class="alerta-min"><b>{{ num(dados.estoque.abaixo_minimo) }}</b><span>abaixo do mínimo</span></div>
            <div><b>{{ num(dados.estoque.saldo_zero) }}</b><span>com saldo zero</span></div>
          </div>
          <div class="duas">
            <div>
              <h3>Entradas × saídas por mês</h3>
              <GraficoBarras :categorias="dados.estoque.movimentos.map((m) => m.rotulo)" unidade="EPIs"
                             :series="[{ nome: 'Entradas', cor: COR.apoio, valores: dados.estoque.movimentos.map((m) => m.entradas) },
                                       { nome: 'Saídas', cor: COR.azul, valores: dados.estoque.movimentos.map((m) => m.saidas) }]" />
            </div>
            <div>
              <h3>Itens abaixo do mínimo</h3>
              <FiltroTabela :linhas="dados.estoque.itens_abaixo" :colunas="colunasEstoque" v-slot="{ linhas: visiveis }">
                <div class="tabela-rolagem lista-estoque">
                  <table>
                    <thead><tr><th v-if="porEmpresa">Empresa</th><th>Unidade</th><th>Item</th><th>CA</th><th>Tam.</th><th class="num">Saldo</th><th class="num">Mínimo</th><th class="num">Falta</th></tr></thead>
                    <tbody>
                      <tr v-for="(s, i) in visiveis" :key="i">
                        <td v-if="porEmpresa">{{ s.empresa }}</td><td>{{ s.unidade }}</td><td>{{ s.item }}</td><td class="numero">{{ s.ca }}</td><td>{{ s.tamanho }}</td>
                        <td class="num numero vermelho">{{ num(s.saldo) }}</td><td class="num numero">{{ num(s.minimo) }}</td><td class="num numero forte">{{ num(s.falta) }}</td>
                      </tr>
                      <tr v-if="!dados.estoque.itens_abaixo.length"><td :colspan="porEmpresa ? 8 : 7" class="fraco">Nenhum item abaixo do mínimo.</td></tr>
                    </tbody>
                  </table>
                </div>
              </FiltroTabela>
            </div>
          </div>
        </template>
        <p v-else class="fraco">{{ empresa ? 'Esta empresa não usa' : 'Nenhuma das empresas usa' }} o controle de estoque de EPI do SOC.</p>
      </section>
    </template>
  </main>
</template>

<style scoped>
.voltar { display: inline-block; margin-bottom: 12px; font-size: 13px; }
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.filtros { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
.filtros label { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.filtros select { max-width: 320px; }
.filtro-unidade { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: -6px 0 14px; font-size: 13px; }
.filtro-unidade button { padding: 2px 8px; font-size: 12px; }
.bloco { margin-top: 16px; }
.atualizando { opacity: .6; transition: opacity .2s; }
.duas { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; }
@media (max-width: 1100px) { .duas { grid-template-columns: 1fr; } }
h3 { font-size: 14px; margin-bottom: 6px; }
.valor.vermelho, td.vermelho { color: var(--st-ocioso); }
td.forte { font-weight: 700; }
.num { text-align: right; }

.auditoria { border: 2px solid var(--destaque); display: flex; flex-direction: column; gap: 12px; }
.aud-topo { display: flex; justify-content: space-between; gap: 20px; flex-wrap: wrap; align-items: flex-end; }
.aud-numero { display: flex; flex-direction: column; gap: 2px; }
.aud-numero .rotulo { font-weight: 700; color: var(--destaque); font-size: 15px; }
.aud-numero .grande { font-size: 44px; font-weight: 800; line-height: 1.1; color: var(--texto); }
.grande.ok { color: var(--texto-087a08); } .grande.at { color: var(--texto-8a5c00); } .grande.cr { color: var(--st-ocioso); }
.aud-partes { display: flex; gap: 22px; flex-wrap: wrap; }
.aud-partes div { display: grid; grid-template-columns: 12px auto; column-gap: 8px; align-items: center; }
.aud-partes i { width: 12px; height: 12px; border-radius: 3px; grid-row: span 2; }
.aud-partes b { font-size: 22px; }
.aud-partes span { grid-column: 2; font-size: 12px; color: var(--texto-2); }
.aud-barra { display: flex; height: 14px; border-radius: 99px; overflow: hidden; gap: 2px; background: var(--superficie-2); }
.aud-barra i { display: block; height: 100%; }
.nota { font-size: 12px; margin: 0; }
.pendencias summary { cursor: pointer; font-weight: 700; color: var(--destaque); padding: 6px 0; }
.pendencias input { margin: 8px 0; width: min(360px, 100%); }
.pendencias .tabela-rolagem { max-height: 60vh; }
.mais { margin-top: 10px; background: var(--superficie); color: var(--destaque); border-color: var(--destaque); font-weight: 600; }
.pill { display: inline-flex; font-size: 12px; font-weight: 700; padding: 2px 9px; border-radius: 99px; }
.pill.ok { background: var(--fundo-e5f5e5); color: var(--texto-087a08); } .pill.at { background: var(--fundo-fff4d6); color: var(--texto-8a5c00); } .pill.cr { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); }
.ponto { display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin-right: 4px; }
.estoque-kpis { display: flex; gap: 28px; flex-wrap: wrap; margin: 8px 0 16px; }
.estoque-kpis div { display: flex; flex-direction: column; }
.estoque-kpis b { font-size: 26px; }
.estoque-kpis span { font-size: 12px; color: var(--texto-2); }
.estoque-kpis .alerta-min b { color: var(--st-ocioso); }
.lista-estoque { max-height: 300px; }
</style>
