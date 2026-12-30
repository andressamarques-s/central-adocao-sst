<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
// Atestados: duas abas. "Recebidos pelo app" (tela 1239 do SOC) e "Absenteísmo" (Exporta Dados 220505, sem CID).
// Só mostra o que já foi extraído; as regras estão em backend/core/atestados.py.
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

const COR = { azul: '#00558C', apoio: '#00B5CC', ok: '#0ca30c', atencao: '#fab219', critico: '#d03b3b', cinza: '#b9c6d3' }
const COR_STATUS = { Aprovados: COR.ok, Reprovados: COR.critico, Pendentes: COR.atencao }
const corDoStatus = (status) => COR_STATUS[status] || COR.cinza  // a legenda e as barras usam a mesma cor
const POR_PAGINA = 50

const periodo = computed(() => periodoDaRota(route.query))
const empresas = ref([])
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')
const limite = ref(POR_PAGINA)

const empresa = computed(() => route.query.empresa || '')
const unidade = computed(() => route.query.unidade || '')
const aba = computed(() => (route.query.aba === 'absenteismo' ? 'absenteismo' : 'recebidos'))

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
    dados.value = await api.atestados({ ...periodo.value, empresa: empresa.value, unidade: unidade.value })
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

const rec = computed(() => dados.value?.recebidos)
const abs = computed(() => dados.value?.absenteismo)
const porEmpresa = computed(() => dados.value?.agrupamento === 'empresa')
const rotuloGrupo = computed(() => (porEmpresa.value ? 'Empresa' : 'Unidade'))
const num = (v) => (v ?? 0).toLocaleString('pt-BR')
const pct = (v) => (v === null || v === undefined ? '—' : `${Math.round(v)}%`)
const dec = (v, sufixo = '') => (v === null || v === undefined ? '—' : `${v.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}${sufixo}`)
const classeTaxa = (p) => (p === null || p === undefined ? 'sem' : p >= 90 ? 'ok' : p >= 75 ? 'at' : 'cr')
const rotulosRec = computed(() => (rec.value?.por_mes || []).map((m) => m.rotulo))
const rotulosAbs = computed(() => (abs.value?.por_mes || []).map((m) => m.rotulo))
const colunasGrupo = computed(() => [
  { rotulo: rotuloGrupo.value, valor: (u) => u.unidade },
  { rotulo: 'Recebidos', valor: (u) => u.recebidos, tipo: 'num', semBusca: true },
  { rotulo: 'Analisados', valor: (u) => u.analisados, tipo: 'num', semBusca: true },
  { rotulo: 'Pendentes', valor: (u) => u.pendentes, tipo: 'num', semBusca: true },
  { rotulo: 'Taxa de análise', valor: (u) => (u.taxa_analise == null ? null : Math.round(u.taxa_analise)), tipo: 'num', semBusca: true },
])
const colunasLista = computed(() => [
  { rotulo: 'Código SOC', valor: (a) => a.funcionario_codigo },
  ...(porEmpresa.value ? [{ rotulo: 'Empresa', valor: (a) => a.empresa }] : []),
  { rotulo: 'Unidade', valor: (a) => a.unidade },
  { rotulo: 'Setor', valor: (a) => a.setor },
  { rotulo: 'Início', valor: (a) => a.inicio, tipo: 'data' },
  { rotulo: 'Fim', valor: (a) => a.fim, tipo: 'data' },
  { rotulo: 'Dias', valor: (a) => a.dias, tipo: 'num', semBusca: true },
  { rotulo: 'Horas', valor: (a) => a.horas },
  { rotulo: 'Aviso', valor: (a) => a.avisos.map((v) => v.texto) },
])
const classeAviso = { reincidente: 'at', longo: 'cr', horas: 'sem' }
</script>

<template>
  <main class="pagina">
    <router-link v-if="unidade && telaLiberada('adocao')" :to="{ path: `/empresa/${empresa}/unidade/${unidade}`, query: { inicio: periodo.inicio, fim: periodo.fim } }" class="voltar">← Voltar à unidade</router-link>
    <router-link v-else-if="route.query.empresa && telaLiberada('adocao')" :to="{ path: `/empresa/${empresa}`, query: { inicio: periodo.inicio, fim: periodo.fim } }" class="voltar">← Voltar à empresa</router-link>

    <div class="cabecalho">
      <div>
        <h1>Atestados</h1>
        <p class="subtitulo">Atestados enviados pelo aplicativo e afastamentos registrados no SOC. Não mostra nome, CPF nem CID.</p>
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

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !dados" class="fraco">Carregando…</p>

    <template v-if="dados">
      <div class="abas" role="tablist">
        <button type="button" role="tab" :aria-selected="aba === 'recebidos'" :class="{ ativa: aba === 'recebidos' }" @click="mudar({ aba: undefined })">Recebidos pelo app</button>
        <button type="button" role="tab" :aria-selected="aba === 'absenteismo'" :class="{ ativa: aba === 'absenteismo' }" @click="mudar({ aba: 'absenteismo' })">Absenteísmo</button>
      </div>

      <!-- Aba 1: atestados enviados pelo aplicativo (tela 1239) -->
      <template v-if="aba === 'recebidos'">
        <p v-if="!rec.total" class="fraco bloco">Não houve atestados recebidos pelo aplicativo no período{{ empresa ? '' : ' (só algumas empresas usam o envio pelo app)' }}.</p>
        <template v-else>
          <section class="grade-kpi bloco" :class="{ atualizando: carregando }">
            <div class="cartao kpi"><div class="rotulo">Recebidos</div><div class="valor">{{ num(rec.total) }}</div><div class="nota">enviados pelo app no período</div></div>
            <div class="cartao kpi"><div class="rotulo">Analisados</div><div class="valor">{{ num(rec.analisados) }}</div><div class="nota">aprovados, reprovados ou com ajuste</div></div>
            <div class="cartao kpi"><div class="rotulo">Taxa de análise</div><div class="valor">{{ pct(rec.taxa_analise) }}</div><div class="nota">analisados ÷ recebidos</div></div>
            <div class="cartao kpi"><div class="rotulo">Pendentes</div><div class="valor" :class="{ amarelo: rec.pendentes }">{{ num(rec.pendentes) }}</div><div class="nota">aguardando análise da equipe</div></div>
            <div class="cartao kpi"><div class="rotulo">Tempo até a análise</div><div class="valor">{{ dec(rec.tempo_mediano_dias, ' d') }}</div><div class="nota">mediana, entre o envio e a última movimentação</div></div>
          </section>

          <div class="duas bloco" :class="{ atualizando: carregando }">
            <section class="cartao">
              <h2>Recebidos por mês</h2>
              <p class="subtitulo">Pela data de envio, separando os já analisados dos pendentes.</p>
              <GraficoBarras empilhado :categorias="rotulosRec" unidade="atestados"
                :series="[{ nome: 'Analisados', cor: COR.azul, valores: rec.por_mes.map((m) => m.analisados) },
                          { nome: 'Pendentes', cor: COR.atencao, valores: rec.por_mes.map((m) => m.pendentes) }]" />
            </section>
            <section class="cartao">
              <h2>Situação dos atestados</h2>
              <p class="subtitulo">Status que o SOC mostra para cada atestado.</p>
              <GraficoBarras horizontal rotulos :altura="Math.max(130, rec.por_status.length * 44 + 40)" unidade="atestados"
                :categorias="rec.por_status.map((s) => s.status)"
                :series="[{ nome: 'Atestados', cor: COR.azul, valores: rec.por_status.map((s) => s.total), cores: rec.por_status.map((s) => corDoStatus(s.status)) }]" />
              <p class="fraco nota">
                <template v-for="(s, i) in rec.por_status" :key="s.status">{{ i ? ' · ' : '' }}<span class="ponto" :style="{ background: corDoStatus(s.status) }"></span>{{ s.status }}: <b>{{ num(s.total) }}</b></template>
              </p>
            </section>
          </div>

          <section class="cartao bloco" :class="{ atualizando: carregando }">
            <h2>Por {{ rotuloGrupo.toLowerCase() }}</h2>
            <p class="subtitulo">A taxa mostra quanto da fila já foi analisada. Verde a partir de 90%, amarelo a partir de 75%.</p>
            <FiltroTabela :linhas="rec.por_unidade" :colunas="colunasGrupo" v-slot="{ linhas: visiveis }">
              <div class="tabela-rolagem alta">
                <table class="tabela-azul">
                  <thead><tr><th>{{ rotuloGrupo }}</th><th class="num">Recebidos</th><th class="num">Analisados</th><th class="num">Pendentes</th><th class="num">Taxa de análise</th></tr></thead>
                  <tbody>
                    <tr v-for="u in visiveis" :key="u.unidade">
                      <td>{{ u.unidade }}</td>
                      <td class="num numero">{{ num(u.recebidos) }}</td>
                      <td class="num numero">{{ num(u.analisados) }}</td>
                      <td class="num numero" :class="{ amarelo: u.pendentes }">{{ num(u.pendentes) }}</td>
                      <td class="num"><span class="pill" :class="classeTaxa(u.taxa_analise)">{{ pct(u.taxa_analise) }}</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </FiltroTabela>
          </section>
        </template>
      </template>

      <!-- Aba 2: absenteísmo (Exporta Dados 220505) -->
      <template v-else>
        <p v-if="!abs.total" class="fraco bloco">Não há atestados com início no período{{ empresa ? '' : ' (só algumas empresas têm atestados lançados no SOC)' }}.</p>
        <template v-else>
          <section class="grade-kpi bloco" :class="{ atualizando: carregando }">
            <div class="cartao kpi"><div class="rotulo">Atestados</div><div class="valor">{{ num(abs.total) }}</div><div class="nota">com início no período</div></div>
            <div class="cartao kpi"><div class="rotulo">Dias afastados</div><div class="valor">{{ num(abs.dias) }}</div><div class="nota">soma dos dias dos atestados</div></div>
            <div class="cartao kpi"><div class="rotulo">Média por atestado</div><div class="valor">{{ dec(abs.media_dias, ' d') }}</div><div class="nota">só os atestados com 1 dia ou mais</div></div>
            <div class="cartao kpi"><div class="rotulo">Pessoas</div><div class="valor">{{ num(abs.pessoas) }}</div><div class="nota">funcionários diferentes</div></div>
            <div class="cartao kpi"><div class="rotulo">Reincidentes</div><div class="valor" :class="{ amarelo: abs.reincidentes }">{{ num(abs.reincidentes) }}</div><div class="nota">2 ou mais atestados no período</div></div>
          </section>

          <div class="duas bloco" :class="{ atualizando: carregando }">
            <section class="cartao">
              <h2>Dias afastados por mês</h2>
              <p class="subtitulo">Soma dos dias dos atestados que começaram em cada mês.</p>
              <GraficoBarras :categorias="rotulosAbs" unidade="dias"
                :series="[{ nome: 'Dias afastados', cor: COR.apoio, valores: abs.por_mes.map((m) => m.dias) }]" />
            </section>
            <section class="cartao">
              <h2>Atestados por mês</h2>
              <p class="subtitulo">Quantidade, sem olhar a duração.</p>
              <GraficoBarras :categorias="rotulosAbs" unidade="atestados"
                :series="[{ nome: 'Atestados', cor: COR.azul, valores: abs.por_mes.map((m) => m.atestados) }]" />
            </section>
          </div>

          <div class="duas bloco" :class="{ atualizando: carregando }">
            <section class="cartao">
              <h2>Duração dos atestados</h2>
              <p class="subtitulo">"Sem dias nem horas" são atestados que o SOC trouxe com 0 dia e 0 hora.</p>
              <GraficoBarras horizontal rotulos :altura="260" unidade="atestados" :categorias="abs.faixas.map((f) => f.faixa)"
                :series="[{ nome: 'Atestados', cor: COR.azul, valores: abs.faixas.map((f) => f.total) }]" />
            </section>
            <section class="cartao">
              <h2>{{ rotuloGrupo }}s com mais dias afastados</h2>
              <p class="subtitulo">As {{ abs.por_unidade.length }} primeiras.</p>
              <GraficoBarras horizontal rotulos :altura="Math.max(130, abs.por_unidade.length * 34 + 40)" unidade="dias"
                :categorias="abs.por_unidade.map((u) => u.nome)"
                :series="[{ nome: 'Dias afastados', cor: COR.azul, valores: abs.por_unidade.map((u) => u.valor) }]" />
            </section>
          </div>

          <section class="cartao bloco" :class="{ atualizando: carregando }">
            <h2>Setores com mais atestados</h2>
            <p class="subtitulo">Os 8 setores com mais atestados no período.</p>
            <GraficoBarras horizontal rotulos :altura="Math.max(130, abs.por_setor.length * 34 + 40)" unidade="atestados"
              :categorias="abs.por_setor.map((s) => s.nome)"
              :series="[{ nome: 'Atestados', cor: COR.azul, valores: abs.por_setor.map((s) => s.valor) }]" />
          </section>

          <section class="cartao bloco" :class="{ atualizando: carregando }">
            <h2>Lista de atestados</h2>
            <p class="subtitulo">A pessoa aparece só pelo código do SOC. Reincidente = 2 ou mais atestados no período; longo = 15 dias ou mais.</p>
            <FiltroTabela :linhas="abs.lista" :colunas="colunasLista" v-slot="{ linhas: visiveis }">
              <div class="tabela-rolagem alta">
                <table>
                  <thead><tr><th>Código SOC</th><th v-if="porEmpresa">Empresa</th><th>Unidade</th><th>Setor</th><th>Início</th><th>Fim</th><th class="num">Dias</th><th>Horas</th><th>Aviso</th></tr></thead>
                  <tbody>
                    <tr v-for="(a, i) in visiveis.slice(0, limite)" :key="i">
                      <td class="numero">{{ a.funcionario_codigo || '—' }}</td><td v-if="porEmpresa">{{ a.empresa }}</td><td>{{ a.unidade }}</td><td>{{ a.setor }}</td>
                      <td class="numero">{{ dataBr(a.inicio) }}</td><td class="numero">{{ a.fim ? dataBr(a.fim) : '—' }}</td>
                      <td class="num numero">{{ a.dias }}</td><td class="numero">{{ a.horas || '—' }}</td>
                      <td><span v-for="v in a.avisos" :key="v.tipo" class="pill" :class="classeAviso[v.tipo]">{{ v.texto }}</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <button v-if="visiveis.length > limite" type="button" class="mais" @click="limite += POR_PAGINA">Mostrar mais</button>
            </FiltroTabela>
            <p v-if="abs.lista_total > abs.lista.length" class="fraco nota">Mostrando os {{ abs.lista.length }} mais recentes de {{ num(abs.lista_total) }}.</p>
          </section>
        </template>
      </template>
    </template>
  </main>
</template>

<style scoped>
.voltar { display: inline-block; margin-bottom: 12px; font-size: 13px; }
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.filtros { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
.filtros label { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.filtro-unidade { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: -6px 0 14px; font-size: 13px; }
.filtro-unidade button { padding: 2px 8px; font-size: 12px; }
.abas { display: flex; gap: 4px; border-bottom: 1px solid var(--borda, var(--borda-dbe3ea)); }
.abas button { background: none; border: 0; border-bottom: 2px solid transparent; border-radius: 0; padding: 8px 16px; color: var(--texto-2); font-weight: 500; cursor: pointer; }
.abas button.ativa { color: var(--destaque); border-bottom-color: var(--destaque); font-weight: 700; }
.bloco { margin-top: 16px; }
.atualizando { opacity: .6; transition: opacity .2s; }
.duas { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; }
@media (max-width: 1100px) { .duas { grid-template-columns: 1fr; } }
.num { text-align: right; }
.valor.amarelo, td.amarelo { color: var(--texto-8a5c00); }
.nota { font-size: 12px; margin: 6px 0 0; }
.ponto { display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin-right: 4px; }
.pill { display: inline-flex; font-size: 12px; font-weight: 700; padding: 2px 9px; border-radius: 99px; margin-right: 4px; }
.pill.ok { background: var(--fundo-e5f5e5); color: var(--texto-087a08); } .pill.at { background: var(--fundo-fff4d6); color: var(--texto-8a5c00); } .pill.cr { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); }
.pill.sem { background: var(--fundo-eef1f4); color: var(--texto-55667a); }
.tabela-rolagem.alta { max-height: 60vh; }
.mais { margin-top: 10px; background: var(--superficie); color: var(--destaque); border-color: var(--destaque); font-weight: 600; }
</style>
