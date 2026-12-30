<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
// Usuários do SOC (só a equipe): logins com o último acesso e as empresas de acesso, para achar quem inativar.
// Fonte: Exporta Dados 208599 (Pessoas/Usuários) e 221841 (Empresas de Acesso), lidos uma vez por semana.
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import { dataBr } from '../periodo.js'
import { pode } from '../sessao.js'
import Autocompletar from '../components/Autocompletar.vue'

const route = useRoute()
const router = useRouter()
const OPCOES_DIAS = [30, 60, 90, 180, 365]
const SITUACAO = { 'Nunca acessou': 'cr', 'Sugerido inativar': 'am', 'Em uso': 'ok' }

const dias = computed(() => Number(route.query.dias) || 90)
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')
const filtro = ref({ busca: '', valores: {} }) // components/FiltroTabela.vue
const aberto = ref('')
const limite = ref(100)
watch(filtro, () => { limite.value = 100 })

async function carregar() {
  carregando.value = true
  erro.value = ''
  try {
    dados.value = await api.usuariosSoc(dias.value)
  } catch (e) {
    erro.value = e.message
  } finally {
    carregando.value = false
  }
}
watch(dias, carregar, { immediate: true })

function mudar(campos) {
  limite.value = 100
  router.replace({ query: { ...route.query, ...campos } })
}

// Filtros do topo e dos cartões (ficam no endereço); a busca e as colunas são do filtro da tabela
const situacao = computed(() => route.query.situacao || '')
const empresa = computed(() => route.query.empresa || '')
const semAutomaticos = computed(() => route.query.automaticos === 'nao')
const soInativas = computed(() => route.query.so_inativas === 'sim')

const filtrados = computed(() =>
  (dados.value?.usuarios || []).filter((u) =>
    (!situacao.value || u.situacao === situacao.value)
    && (!empresa.value || u.todas_empresas === 'Sim' || u.empresas.some((e) => e.empresa_codigo === empresa.value))
    && (!semAutomaticos.value || u.login_automatico === 'Não')
    && (!soInativas.value || u.so_empresas_inativas === 'Sim')))
const COLUNAS = [
  { rotulo: 'Usuário', valor: (u) => [u.nome, u.login, u.email, u.codigo] },
  { rotulo: 'Situação', valor: (u) => u.situacao, lista: true, ordem: Object.keys(SITUACAO) },
  { rotulo: 'Último acesso', valor: (u) => u.ultimo_acesso, tipo: 'data' },
  { rotulo: 'Dias', valor: (u) => u.dias, tipo: 'num', semBusca: true },
  { rotulo: 'Empresas de acesso', valor: (u) => (u.todas_empresas === 'Sim' ? 'Todas as empresas' : u.empresas.map((e) => e.empresa_nome)) },
]
const COLUNAS_EMPRESAS = [
  { rotulo: 'Código', valor: (e) => e.empresa_codigo },
  { rotulo: 'Empresa', valor: (e) => e.empresa_nome },
  { rotulo: 'Empresa ativa', valor: (e) => e.empresa_ativa, lista: true },
]

const ind = computed(() => dados.value?.indicadores)
const num = (v) => (v ?? 0).toLocaleString('pt-BR')
function lidoEm(d) {
  return d ? `${dataBr(d.slice(0, 10))} às ${d.slice(11, 16)}` : 'ainda não lida'
}
function empresasResumo(u) {
  if (u.todas_empresas === 'Sim') return 'Todas as empresas'
  if (!u.empresas.length) return u.qtd_empresas === null ? 'Não lidas' : 'Nenhuma'
  const nomes = u.empresas.slice(0, 2).map((e) => e.empresa_nome).join(', ')
  return u.empresas.length > 2 ? `${nomes} e mais ${u.empresas.length - 2}` : nomes
}
function baixar() {
  window.location.href = api.urlUsuariosSocExcel(dias.value)
}
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>Usuários do SOC</h1>
        <p class="subtitulo">
          Logins ativos no SOC, com o último acesso e as empresas que cada um enxerga, para decidir quem inativar.
          Uso interno. Leitura semanal, a última em {{ lidoEm(dados?.lido_em) }}.
        </p>
      </div>
      <div class="filtros">
        <label>
          <span class="fraco">Sem acesso há mais de</span>
          <select :value="dias" @change="mudar({ dias: $event.target.value })" aria-label="Dias sem acesso">
            <option v-for="d in OPCOES_DIAS" :key="d" :value="d">{{ d }} dias</option>
          </select>
        </label>
        <button v-if="pode('usuarios', 'exportar')" type="button" :disabled="!ind?.total" @click="baixar">Baixar Excel</button>
      </div>
    </div>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !dados" class="fraco">Carregando…</p>
    <p v-else-if="dados && !ind.total" class="cartao">Nenhum usuário lido ainda. Rode <code>python manage.py auditar_usuarios_soc</code> no servidor.</p>

    <template v-if="dados && ind.total">
      <section class="grade-kpi" :class="{ atualizando: carregando }">
        <button type="button" class="cartao kpi destaque" :class="{ marcado: !situacao }" @click="mudar({ situacao: undefined })">
          <div class="rotulo">Logins ativos</div><div class="valor">{{ num(ind.total) }}</div>
          <div class="nota">{{ num(ind.todas_empresas) }} acessam todas as empresas</div></button>
        <button type="button" class="cartao kpi" :class="{ marcado: situacao === 'Nunca acessou' }" @click="mudar({ situacao: 'Nunca acessou' })">
          <div class="rotulo">Nunca acessaram</div><div class="valor vermelho">{{ num(ind.nunca) }}</div>
          <div class="nota">sem data de último acesso</div></button>
        <button type="button" class="cartao kpi" :class="{ marcado: situacao === 'Sugerido inativar' }" @click="mudar({ situacao: 'Sugerido inativar' })">
          <div class="rotulo">Sugerido inativar</div><div class="valor laranja">{{ num(ind.inativar) }}</div>
          <div class="nota">sem acesso há mais de {{ dados.dias }} dias</div></button>
        <button type="button" class="cartao kpi" :class="{ marcado: situacao === 'Em uso' }" @click="mudar({ situacao: 'Em uso' })">
          <div class="rotulo">Em uso</div><div class="valor verde">{{ num(ind.em_uso) }}</div>
          <div class="nota">acessaram nos últimos {{ dados.dias }} dias</div></button>
        <div class="cartao kpi">
          <div class="rotulo">Logins automáticos</div><div class="valor">{{ num(ind.automaticos) }}</div>
          <div class="nota">gerados pelo SOC (nome + número)<template v-if="ind.so_inativas"> · {{ num(ind.so_inativas) }} só com empresas inativas</template></div></div>
      </section>

      <section class="cartao bloco" :class="{ atualizando: carregando }">
        <div class="barra-tabela">
          <div><h2>Usuários</h2><p class="subtitulo">Os que nunca acessaram vêm primeiro, depois os mais tempo parados. Clique para ver as empresas.</p></div>
          <div class="filtros">
            <Autocompletar :model-value="empresa" :opcoes="dados.empresas" vazio="Todas as empresas" rotulo="Empresa" limpavel
              @update:model-value="v => mudar({ empresa: v || undefined })" />
            <label class="marca"><input type="checkbox" :checked="semAutomaticos" @change="mudar({ automaticos: $event.target.checked ? 'nao' : undefined })" /> Esconder automáticos</label>
            <label class="marca"><input type="checkbox" :checked="soInativas" @change="mudar({ so_inativas: $event.target.checked ? 'sim' : undefined })" /> Só empresas inativas</label>
          </div>
        </div>
        <p class="fraco contagem">{{ num(filtrados.length) }} de {{ num(ind.total) }} usuários</p>
        <FiltroTabela v-model:estado="filtro" :linhas="filtrados" :colunas="COLUNAS" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem">
            <table class="tabela-azul">
              <thead><tr><th>Usuário</th><th>Situação</th><th>Último acesso</th><th class="num">Dias</th><th>Empresas de acesso</th></tr></thead>
              <tbody>
                <template v-for="u in visiveis.slice(0, limite)" :key="u.codigo">
                  <tr class="clicavel" @click="aberto = aberto === u.codigo ? '' : u.codigo">
                    <td><b>{{ u.nome || u.login }}</b>
                      <span v-if="u.login_automatico === 'Sim'" class="etiqueta" title="Login gerado pelo SOC (nome colado + número)">automático</span>
                      <span class="fraco detalhe">{{ u.login }}<template v-if="u.email"> · {{ u.email }}</template> · cód. {{ u.codigo }}</span></td>
                    <td><span class="chip" :class="SITUACAO[u.situacao]">{{ u.situacao }}</span></td>
                    <td>{{ dataBr(u.ultimo_acesso) }}</td>
                    <td class="num numero">{{ u.dias === null ? '—' : num(u.dias) }}</td>
                    <td>{{ empresasResumo(u) }}
                      <span v-if="u.so_empresas_inativas === 'Sim'" class="etiqueta" title="Todas as empresas que este login acessa estão inativas">só inativas</span></td>
                  </tr>
                  <tr v-if="aberto === u.codigo" class="detalhes">
                    <td colspan="5">
                      <p v-if="u.todas_empresas === 'Sim'" class="fraco">Acessa todas as empresas.</p>
                      <p v-else-if="!u.empresas.length" class="fraco">{{ u.qtd_empresas === null ? 'Empresas ainda não lidas para este usuário.' : 'Nenhuma empresa de acesso.' }}</p>
                      <FiltroTabela v-else :linhas="u.empresas" :colunas="COLUNAS_EMPRESAS" :minimo="8" v-slot="{ linhas: daPessoa }">
                        <table>
                          <thead><tr><th>Código</th><th>Empresa</th><th>Empresa ativa</th></tr></thead>
                          <tbody>
                            <tr v-for="e in daPessoa" :key="e.empresa_codigo">
                              <td>{{ e.empresa_codigo }}</td><td>{{ e.empresa_nome }}</td>
                              <td><span class="chip" :class="e.empresa_ativa === 'Sim' ? 'ok' : 'cr'">{{ e.empresa_ativa }}</span></td>
                            </tr>
                          </tbody>
                        </table>
                      </FiltroTabela>
                    </td>
                  </tr>
                </template>
                <tr v-if="!filtrados.length"><td colspan="5" class="fraco">Nenhum usuário com esse filtro.</td></tr>
              </tbody>
            </table>
          </div>
          <button v-if="visiveis.length > limite" type="button" class="mais" @click="limite += 100">Mostrar mais</button>
        </FiltroTabela>
        <p class="fraco nota">Esta tela só mostra os dados: a inativação é feita no próprio SOC. O Excel traz também uma aba com uma linha por usuário e empresa.</p>
      </section>
    </template>
  </main>
</template>

<style scoped>
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 12px; }
.cabecalho .subtitulo { max-width: 720px; }
.filtros { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
.filtros label { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.filtros select { max-width: 300px; }
.bloco { margin-top: 16px; }
.atualizando { opacity: .6; transition: opacity .2s; }
button.kpi { all: unset; box-sizing: border-box; cursor: pointer; background: var(--superficie); border: 1px solid var(--borda); border-radius: 12px; padding: 16px; }
button.kpi:hover { border-color: var(--destaque); }
button.kpi:focus-visible { outline: 2px solid var(--destaque); outline-offset: 2px; }
button.kpi.marcado { box-shadow: inset 0 0 0 2px var(--destaque); }
.kpi.destaque { background: var(--marca); border-color: var(--destaque); }
.kpi.destaque.marcado { box-shadow: inset 0 0 0 2px #fff; }
.kpi.destaque .rotulo, .kpi.destaque .nota { color: rgba(255, 255, 255, .85); }
.kpi.destaque .valor { color: #fff; }
.valor.verde { color: var(--texto-087a08); } .valor.vermelho { color: var(--st-ocioso); } .valor.laranja { color: var(--texto-b35c00); }
.barra-tabela { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: flex-start; margin-bottom: 4px; }
.marca { white-space: nowrap; }
.contagem { font-size: 12px; margin: 0 0 8px; }
.chip { display: inline-block; font-size: 12px; font-weight: 700; border-radius: 99px; padding: 1px 8px; border: 1px solid; white-space: nowrap; }
.chip.ok { background: var(--fundo-e5f5e5); color: var(--texto-087a08); border-color: var(--borda-b9e3c3); }
.chip.cr { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); border-color: var(--borda-f3c1c1); }
.chip.am { background: var(--fundo-fff1e0); color: var(--texto-8a4600); border-color: var(--borda-f3cf9f); }
.etiqueta { display: inline-block; margin-left: 6px; font-size: 11px; font-weight: 700; color: var(--texto-5a5a7a); background: var(--fundo-eceef5); border-radius: 99px; padding: 0 7px; }
tr.clicavel { cursor: pointer; }
tr.detalhes > td { background: var(--superficie-2); }
tr.detalhes table { background: var(--superficie); font-size: 13px; }
.detalhe { display: block; font-size: 12px; }
.num { text-align: right; }
.nota { font-size: 12px; margin: 8px 0 0; }
.mais { margin-top: 10px; }
.tabela-rolagem { max-height: 75vh; }
</style>
