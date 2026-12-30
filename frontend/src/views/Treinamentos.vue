<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import FiltroPeriodo from '../components/FiltroPeriodo.vue'
import Autocompletar from '../components/Autocompletar.vue'
import GraficoBarras from '../components/GraficoBarras.vue'
import { periodoDaRota } from '../periodo.js'
import { telaLiberada } from '../sessao.js'

const route = useRoute()
const router = useRouter()
const AZUL = '#00558C'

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
    dados.value = await api.treinamentos({ ...periodo.value, empresa: empresa.value, unidade: unidade.value })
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
const colunasUnidades = computed(() => [
  { rotulo: 'Unidade', valor: (u) => [u.unidade, ...(empresa.value ? [] : [u.empresa])] },
  { rotulo: 'Turmas', valor: (u) => u.turmas, tipo: 'num', semBusca: true },
  { rotulo: 'Participantes', valor: (u) => u.participantes, tipo: 'num', semBusca: true },
  { rotulo: 'Registros de presença', valor: (u) => u.chamadas, tipo: 'num', semBusca: true },
  { rotulo: 'Presenças', valor: (u) => u.presencas, tipo: 'num', semBusca: true },
  { rotulo: 'Presença', valor: (u) => (u.presenca_pct == null ? null : Math.round(u.presenca_pct)), tipo: 'num', semBusca: true },
])
const num = (v) => (v ?? 0).toLocaleString('pt-BR')
const pct = (v) => (v === null || v === undefined ? '—' : `${Math.round(v)}%`)
function classePresenca(p) {
  if (p === null) return 'cz'
  return p >= 85 ? 'ok' : p >= 70 ? 'at' : 'cr'
}
</script>

<template>
  <main class="pagina">
    <router-link v-if="unidade && telaLiberada('adocao')" :to="{ path: `/empresa/${empresa}/unidade/${unidade}`, query: { inicio: periodo.inicio, fim: periodo.fim } }" class="voltar">← Voltar à unidade</router-link>
    <router-link v-else-if="empresa && telaLiberada('adocao')" :to="{ path: `/empresa/${empresa}`, query: { inicio: periodo.inicio, fim: periodo.fim } }" class="voltar">← Voltar à empresa</router-link>

    <div class="cabecalho">
      <div>
        <h1>Treinamentos SOC</h1>
        <p class="subtitulo">Turmas, participantes e presença dos cursos.</p>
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
      <section class="grade-kpi" :class="{ atualizando: carregando }">
        <div class="cartao kpi"><div class="rotulo">Turmas</div><div class="valor">{{ num(ind.turmas) }}</div><div class="nota">com lista de presença no período</div></div>
        <div class="cartao kpi"><div class="rotulo">Participantes</div><div class="valor">{{ num(ind.participantes) }}</div><div class="nota">funcionários diferentes</div></div>
        <div class="cartao kpi"><div class="rotulo">Presença</div><div class="valor">{{ pct(ind.presenca_pct) }}</div>
          <div class="nota">{{ num(ind.presencas) }} presenças em {{ num(ind.chamadas) }} registros de presença · {{ num(ind.faltosos) }} inscrições sem nenhuma presença</div></div>
      </section>

      <div class="duas bloco" :class="{ atualizando: carregando }">
        <section class="cartao">
          <h2>Participantes por mês</h2>
          <p class="subtitulo">Funcionários em turmas com lista de presença.</p>
          <GraficoBarras :categorias="dados.por_mes.map((m) => m.rotulo)" unidade="participantes"
                         :series="[{ nome: 'Participantes', cor: AZUL, valores: dados.por_mes.map((m) => m.participantes) }]" />
        </section>
        <section class="cartao">
          <h2>Cursos mais aplicados</h2>
          <p class="subtitulo">Os 10 cursos com mais participantes no período.</p>
          <GraficoBarras horizontal rotulos :altura="Math.max(120, dados.cursos.length * 32 + 30)" :categorias="dados.cursos.map((c) => c.curso)" unidade="participantes"
                         :series="[{ nome: 'Participantes', cor: AZUL, valores: dados.cursos.map((c) => c.participantes) }]" />
        </section>
      </div>

      <section class="cartao bloco" :class="{ atualizando: carregando }">
        <h2>Presença por unidade</h2>
        <p class="subtitulo">Presença = dias com presença ÷ dias previstos. Cada participante conta uma vez por dia de turma.</p>
        <FiltroTabela :linhas="dados.por_unidade" :colunas="colunasUnidades" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem">
            <table class="tabela-azul">
              <thead><tr><th>Unidade</th><th class="num">Turmas</th><th class="num">Participantes</th><th class="num">Registros de presença</th><th class="num">Presenças</th><th class="num">Presença</th></tr></thead>
              <tbody>
                <tr v-for="u in visiveis" :key="u.unidade + u.empresa">
                  <td>{{ u.unidade }}<span v-if="!empresa" class="fraco detalhe">{{ u.empresa }}</span></td>
                  <td class="num numero">{{ num(u.turmas) }}</td><td class="num numero">{{ num(u.participantes) }}</td>
                  <td class="num numero">{{ num(u.chamadas) }}</td><td class="num numero">{{ num(u.presencas) }}</td>
                  <td class="num"><span class="pill" :class="classePresenca(u.presenca_pct)">{{ pct(u.presenca_pct) }}</span></td>
                </tr>
                <tr v-if="!dados.por_unidade.length"><td colspan="6" class="fraco">Nenhuma turma com lista de presença no período.</td></tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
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
.num { text-align: right; }
.detalhe { display: block; font-size: 12px; }
.nota { font-size: 12px; margin: 8px 0 0; }
.pill { display: inline-flex; font-size: 12px; font-weight: 700; padding: 2px 9px; border-radius: 99px; white-space: nowrap; }
.pill.ok { background: var(--fundo-e5f5e5); color: var(--texto-087a08); } .pill.at { background: var(--fundo-fff4d6); color: var(--texto-8a5c00); }
.pill.cr { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); } .pill.cz { background: var(--superficie-2); color: var(--texto-2); }
</style>
