<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
import { carteiraLigada } from '../carteira.js'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import FiltroPeriodo from '../components/FiltroPeriodo.vue'
import GraficoSituacao from '../components/GraficoSituacao.vue'
import SeloSituacao from '../components/SeloSituacao.vue'
import { dataBr, periodoDaRota } from '../periodo.js'
import { SITUACOES } from '../situacao.js'

const route = useRoute()
const router = useRouter()

const periodo = computed(() => periodoDaRota(route.query))
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')
const ordem = ref('vitalidade')
const recorte = ref(null) // {modulo, situacao} vindo do clique no gráfico

async function carregar() {
  carregando.value = true
  erro.value = ''
  try {
    dados.value = await api.painel(periodo.value)
    // Diretor com uma unidade só vai direto para ela
    const unicas = dados.value.unidades_liberadas
    if (!dados.value.empresas.length && unicas.length === 1) {
      router.replace({ path: `/empresa/${unicas[0].empresa_codigo}/unidade/${unicas[0].codigo}`, query: route.query })
    }
  } catch (e) {
    erro.value = e.message
  } finally {
    carregando.value = false
  }
}
watch(periodo, carregar, { immediate: true })

function mudarPeriodo(p) {
  router.replace({ query: { ...route.query, ...p } })
}

const modulosConsiderados = computed(() => (dados.value?.modulos || []).filter((m) => !m.pendente))
const tituloModulo = (chave) => dados.value?.modulos.find((m) => m.chave === chave)?.titulo

const indicadores = computed(() => {
  const d = dados.value
  if (!d || !d.empresas.length) return null
  const n = d.empresas.length
  // Em %: cada empresa tem o seu número de módulos (hospital 14, sede administrativa 10, ou o ajuste da equipe)
  const media = d.empresas.reduce((s, e) => s + emUso(e), 0) / n
  const parados = d.empresas.filter((e) => e.vitalidade === 0).length
  const usoPorModulo = modulosConsiderados.value.map((m) => ({
    titulo: m.titulo,
    vivas: d.empresas.filter((e) => ['ATIVO', 'ATENCAO'].includes(e.modulos[m.chave].situacao)).length,
  })).sort((a, b) => b.vivas - a.vivas)
  return { n, media, parados, maisUsado: usoPorModulo[0] }
})

function emUso(e) {
  return e.total_modulos ? (e.vitalidade / e.total_modulos) * 100 : 0
}

const colunas = computed(() => [
  { rotulo: 'Empresa', valor: (e) => [e.nome, e.codigo, e.uf] },
  { rotulo: 'Em uso', valor: (e) => e.vitalidade, tipo: 'num', semBusca: true },
  ...(dados.value?.modulos || []).map((m) => (
    { rotulo: m.titulo, valor: (e) => SITUACOES[e.modulos[m.chave].situacao]?.rotulo, lista: true, semBusca: true })),
])
const linhas = computed(() => {
  if (!dados.value) return []
  let lista = dados.value.empresas
  if (recorte.value) lista = lista.filter((e) => e.modulos[recorte.value.modulo].situacao === recorte.value.situacao)
  return [...lista].sort((a, b) =>
    ordem.value === 'nome' ? a.nome.localeCompare(b.nome, 'pt-BR')
      : emUso(b) - emUso(a) || b.amplitude - a.amplitude || a.nome.localeCompare(b.nome, 'pt-BR'))
})

function detalheCelula(m) {
  if (m.situacao === 'PENDENTE') return 'módulo ainda sem fonte de dados'
  if (m.situacao === 'NAO SE APLICA') return 'não se aplica a esta empresa'
  if (!m.ultima) return 'nenhum registro'
  return `último em ${dataBr(m.ultima)} (${m.dias} dias) · ${m.qtd} no período`
}
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>Adoção dos módulos</h1>
        <p class="subtitulo" v-if="dados">
          Situação em {{ dataBr(dados.fim) }}: Ativo = movimento nos últimos {{ dados.regua.ativo }} dias,
          Atenção = até {{ dados.regua.atencao }} dias, Inativo = acima de {{ dados.regua.ocioso }} dias.
        </p>
      </div>
      <FiltroPeriodo :inicio="periodo.inicio" :fim="periodo.fim" @mudar="mudarPeriodo" />
    </div>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !dados" class="fraco">Carregando…</p>
    <p v-else-if="dados && !dados.empresas.length && !dados.unidades_liberadas.length" class="cartao">
      Nenhuma empresa liberada para o seu usuário. Peça acesso à equipe de suporte.
    </p>

    <section v-if="dados && dados.unidades_liberadas.length" class="cartao bloco-unidades">
      <h2>Suas unidades</h2>
      <p class="subtitulo">{{ carteiraLigada() ? 'Unidades da sua carteira.' : 'Unidades liberadas para o seu usuário.' }}</p>
      <ul class="lista-unidades">
        <li v-for="u in dados.unidades_liberadas" :key="u.empresa_codigo + '-' + u.codigo">
          <router-link :to="{ path: `/empresa/${u.empresa_codigo}/unidade/${u.codigo}`, query: route.query }">{{ u.nome }}</router-link>
          <span class="fraco">{{ u.empresa_nome }}</span>
        </li>
      </ul>
    </section>

    <template v-if="dados && dados.empresas.length">
      <section class="grade-kpi" :class="{ atualizando: carregando }">
        <div class="cartao kpi">
          <div class="rotulo">Empresas acompanhadas</div>
          <div class="valor">{{ indicadores.n }}</div>
          <div class="nota">ativas no cadastro do SOC</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Módulos em uso, em média</div>
          <div class="valor">{{ Math.round(indicadores.media) }}%</div>
          <div class="nota">dos módulos que se aplicam a cada empresa, situação entre ativas ou em atenção</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Empresas sem nenhum módulo em uso</div>
          <div class="valor">{{ indicadores.parados }}</div>
          <div class="nota">sem movimento em {{ dados.regua.atencao }} dias</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Módulo mais usado</div>
          <div class="valor texto-medio">{{ indicadores.maisUsado.titulo }}</div>
          <div class="nota">em uso em {{ indicadores.maisUsado.vivas }} empresas</div>
        </div>
      </section>

      <section class="cartao bloco">
        <h2>Situação por módulo</h2>
        <p class="subtitulo">Número de empresas em cada situação. Clique numa barra para filtrar a tabela.</p>
        <GraficoSituacao :modulos="dados.modulos" :empresas="dados.empresas" @selecionar="recorte = $event" />
      </section>

      <section class="cartao bloco">
        <div class="barra-tabela">
          <div>
            <h2>Empresas</h2>
            <p class="subtitulo">Passe o mouse num ícone para ver a data do último movimento. Clique na empresa para o detalhe e a visão por unidade.</p>
          </div>
          <div class="controles">
            <span v-if="recorte" class="recorte">
              {{ tituloModulo(recorte.modulo) }}: {{ SITUACOES[recorte.situacao].rotulo }}
              <button class="fantasma" aria-label="Limpar filtro" @click="recorte = null">✕</button>
            </span>
            <select v-model="ordem" aria-label="Ordenar">
              <option value="vitalidade">Mais módulos em uso</option>
              <option value="nome">Nome</option>
            </select>
          </div>
        </div>

        <div class="legenda">
          <SeloSituacao v-for="(s, chave) in SITUACOES" :key="chave" :situacao="chave" />
        </div>

        <FiltroTabela :linhas="linhas" :colunas="colunas" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem">
            <table>
              <thead>
                <tr>
                  <th>Empresa</th>
                  <th class="num">Em uso</th>
                  <th v-for="m in dados.modulos" :key="m.chave" class="mod"><span>{{ m.titulo }}</span></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="e in visiveis" :key="e.codigo">
                  <td class="empresa">
                    <router-link :to="{ path: `/empresa/${e.codigo}`, query: route.query }">{{ e.nome }}</router-link>
                    <span class="fraco codigo">{{ e.codigo }}<template v-if="e.uf"> · {{ e.uf }}</template></span>
                  </td>
                  <td class="num numero">{{ e.vitalidade }}/{{ e.total_modulos }}</td>
                  <td v-for="m in dados.modulos" :key="m.chave" class="celula">
                    <SeloSituacao compacto :situacao="e.modulos[m.chave].situacao" :detalhe="`${m.titulo}: ${detalheCelula(e.modulos[m.chave])}`" />
                  </td>
                </tr>
                <tr v-if="!linhas.length"><td :colspan="dados.modulos.length + 2" class="fraco">Nenhuma empresa com esse filtro.</td></tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
      </section>
    </template>
  </main>
</template>

<style scoped>
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.cabecalho .subtitulo { margin-bottom: 0; max-width: 640px; }
.bloco { margin-top: 16px; }
.atualizando { opacity: 0.6; transition: opacity .2s; }
.texto-medio { font-size: 20px; padding-top: 6px; }
.barra-tabela { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: flex-start; }
.controles { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.recorte { display: inline-flex; align-items: center; gap: 2px; background: var(--superficie-2); border-radius: 999px; padding: 2px 4px 2px 12px; font-size: 13px; }
.recorte button { padding: 2px 8px; }
.legenda { display: flex; gap: 8px; flex-wrap: wrap; margin: 4px 0 12px; }
.tabela-rolagem { max-height: 70vh; }
th.mod { padding: 6px 2px; vertical-align: bottom; height: 130px; }
th.mod span { writing-mode: vertical-rl; transform: rotate(180deg); white-space: nowrap; display: inline-block; }
.num { text-align: right; white-space: nowrap; }
.celula { padding: 4px 2px; text-align: center; }
.empresa { min-width: 220px; }
.empresa a { display: block; color: var(--texto); font-weight: 500; }
.codigo { font-size: 12px; }
.bloco-unidades { margin-bottom: 16px; }
.lista-unidades { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 8px; }
.lista-unidades li { display: flex; flex-direction: column; padding: 10px 12px; border: 1px solid var(--grade); border-radius: 8px; }
.lista-unidades a { font-weight: 500; }
.lista-unidades .fraco { font-size: 12px; }
</style>
