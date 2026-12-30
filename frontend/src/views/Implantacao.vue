<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
// Implantação e suporte: treinamentos de implantação por unidade (todos) e chamados do suporte (só a equipe).
// Fonte: planilha "Controles Suporte de Sistemas" (Google Sheets), lida várias vezes por dia.
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import FiltroPeriodo from '../components/FiltroPeriodo.vue'
import Autocompletar from '../components/Autocompletar.vue'
import GraficoBarras from '../components/GraficoBarras.vue'
import { dataBr, periodoDaRota } from '../periodo.js'
import { pode, sessao } from '../sessao.js'

const route = useRoute()
const router = useRouter()
const SITUACAO = { REALIZADO: ['✓', 'ok', 'Realizado'], ATRASADO: ['!', 'cr', 'Previsto e atrasado'], PREVISTO: ['○', 'az', 'Previsto'] }

const aba = computed(() => (route.query.aba === 'chamados' && sessao.equipe ? 'chamados' : 'treinamentos'))
const empresa = computed(() => route.query.empresa || '')
// Chamados: padrão = ano atual (01/01 até hoje); só os de 2026 em diante interessam
const periodo = computed(() => {
  const p = periodoDaRota(route.query)
  return route.query.inicio ? p : { ...p, inicio: `${p.fim.slice(0, 4)}-01-01` }
})
const empresas = ref([])
const treinos = ref(null)
const chamados = ref(null)
const pendentes = ref(null)
const carregando = ref(false)
const erro = ref('')
const aberta = ref('')
const limite = ref(50)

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
    if (aba.value === 'treinamentos') {
      treinos.value = await api.implantacao({ empresa: empresa.value, responsavel: route.query.responsavel, mostrar: route.query.mostrar })
      limite.value = 50
    } else {
      chamados.value = await api.chamados({ ...periodo.value, empresa: empresa.value, demanda: route.query.demanda })
      if (!empresa.value) pendentes.value = await api.correspondencias()
    }
  } catch (e) {
    erro.value = e.message === 'Erro 404' ? 'Empresa não encontrada ou sem acesso para o seu usuário.' : e.message
  } finally {
    carregando.value = false
  }
}
watch(() => [aba.value, empresa.value, route.query.responsavel, route.query.mostrar, route.query.demanda, periodo.value], carregar, { immediate: true })

function mudar(campos) {
  router.replace({ query: { ...route.query, ...campos } })
}

const num = (v) => (v ?? 0).toLocaleString('pt-BR')
const pct = (v) => (v === null || v === undefined ? '—' : `${Math.round(v)}%`)
function duracao(min) {
  if (min === null || min === undefined) return '—'
  if (min >= 1440) return `${Math.floor(min / 1440)}d ${Math.floor((min % 1440) / 60)}h`
  return `${Math.floor(min / 60)}h ${String(min % 60).padStart(2, '0')}min`
}
function lidoEm(d) {
  return d ? `${dataBr(d.slice(0, 10))} às ${d.slice(11, 16)}` : 'ainda não lida'
}

// ---------------- treinamentos
const ti = computed(() => treinos.value?.indicadores)
const colunasUnidades = [
  { rotulo: 'Unidade', valor: (u) => [u.nome, u.instituicao, u.cidade] },
  { rotulo: 'Empresa', valor: (u) => u.empresas },
  { rotulo: 'Suporte', valor: (u) => u.responsavel },
  { rotulo: 'Treinamentos', valor: (u) => u.modulos.map((m) => `${m.titulo} · ${SITUACAO[m.situacao][2]}`) },
  { rotulo: 'Faltam', valor: (u) => u.faltam, tipo: 'num', semBusca: true },
]
const colunasDetalhe = [
  { rotulo: 'Módulo', valor: (m) => m.titulo }, { rotulo: 'Situação', valor: (m) => SITUACAO[m.situacao][2] },
  { rotulo: 'Previsto para', valor: (m) => m.data_prevista, tipo: 'data' },
  { rotulo: 'Responsável previsto', valor: (m) => m.responsavel_previsto },
  { rotulo: 'Realizado em', valor: (m) => m.data_realizacao, tipo: 'data' },
  { rotulo: 'Responsável', valor: (m) => m.responsavel_realizacao },
]
function largura(m, chave) {
  const total = m.realizado + m.atrasado + m.previsto
  return total ? (m[chave] / total) * 100 : 0
}

// ---------------- chamados
const ci = computed(() => chamados.value?.indicadores)
const colunasChamados = [
  { rotulo: 'Empresa', valor: (l) => l.empresa },
  { rotulo: 'Chamados', valor: (l) => l.chamados, tipo: 'num', semBusca: true },
  { rotulo: 'Por 100 vidas', valor: (l) => l.por_100_vidas, tipo: 'num', semBusca: true },
  { rotulo: 'Tempo mediano', valor: (l) => l.tempo_mediano, tipo: 'num', semBusca: true },
  { rotulo: 'Categoria mais comum', valor: (l) => l.categoria },
]
const colunasPendentes = [
  { rotulo: 'Nome na planilha', valor: (p) => p.nome },
  { rotulo: 'Onde aparece', valor: (p) => p.origem },
  { rotulo: 'Chamados', valor: (p) => p.chamados, tipo: 'num', semBusca: true },
  { rotulo: 'Corresponde à empresa', valor: (p) => p.sugeridas.map((e) => e.nome) },
]
const maxCategoria = computed(() => Math.max(1, ...(chamados.value?.categorias || []).map((c) => c.qtd)))
const escolha = ref({})
// Opções de "corresponde à empresa" de um nome da planilha: sugeridas primeiro, depois as demais (guardadas por nome para não remontar a cada desenho)
const guardadasDe = new WeakMap()
function opcoesCorrespondente(p) {
  let lista = guardadasDe.get(p)
  if (!lista) {
    const sugeridas = new Set(p.sugeridas.map((e) => e.codigo))
    lista = [{ valor: 'nao_cliente', rotulo: 'Não é empresa cliente' },
      ...p.sugeridas.map((e) => ({ valor: e.codigo, rotulo: `${e.nome} (sugerida)` })),
      ...pendentes.value.empresas.filter((e) => !sugeridas.has(e.codigo)).map((e) => ({ valor: e.codigo, rotulo: e.nome }))]
    guardadasDe.set(p, lista)
  }
  return lista
}
const salvando = ref('')
async function definir(p) {
  const valor = escolha.value[p.nome_busca]
  if (!valor) return
  salvando.value = p.nome_busca
  try {
    await api.definirCorrespondencia(valor === 'nao_cliente' ? { nome: p.nome, nao_cliente: true } : { nome: p.nome, empresa_codigo: valor })
    await carregar()
  } catch (e) {
    erro.value = e.message
  } finally {
    salvando.value = ''
  }
}
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>Implantação e suporte</h1>
        <p class="subtitulo">
          {{ aba === 'treinamentos' ? 'Treinamentos de implantação de cada unidade, por módulo do SOC.' : 'Chamados atendidos pelo suporte (uso interno). Sem o nome de quem abriu o chamado nem a descrição.' }}
          Fonte: planilha "Controles Suporte de Sistemas", lida em {{ lidoEm((aba === 'treinamentos' ? treinos : chamados)?.lido_em) }}.
        </p>
      </div>
      <div class="filtros">
        <label>
          <span class="fraco">Empresa</span>
          <Autocompletar :model-value="empresa" :opcoes="empresas" vazio="Todas" rotulo="Empresa" limpavel
            @update:model-value="v => mudar({ empresa: v || undefined })" />
        </label>
        <label v-if="aba === 'treinamentos' && treinos?.responsaveis?.length">
          <span class="fraco">Suporte</span>
          <select :value="route.query.responsavel || ''" @change="mudar({ responsavel: $event.target.value || undefined })" aria-label="Responsável do suporte">
            <option value="">Todos</option>
            <option v-for="r in treinos.responsaveis" :key="r" :value="r">{{ r }}</option>
          </select>
        </label>
        <template v-if="aba === 'chamados'">
          <label v-if="chamados?.opcoes_demanda?.length">
            <span class="fraco">Demanda</span>
            <select :value="route.query.demanda || ''" @change="mudar({ demanda: $event.target.value || undefined })" aria-label="Demanda">
              <option value="">Todas</option>
              <option v-for="d in chamados.opcoes_demanda" :key="d" :value="d">{{ d }}</option>
            </select>
          </label>
          <FiltroPeriodo :inicio="periodo.inicio" :fim="periodo.fim" @mudar="mudar" />
        </template>
      </div>
    </div>

    <nav v-if="sessao.equipe" class="abas" role="tablist">
      <button role="tab" :aria-selected="aba === 'treinamentos'" :class="{ ativa: aba === 'treinamentos' }" @click="mudar({ aba: undefined })">Treinamentos de implantação</button>
      <button role="tab" :aria-selected="aba === 'chamados'" :class="{ ativa: aba === 'chamados' }" @click="mudar({ aba: 'chamados' })">Chamados de suporte</button>
    </nav>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !(aba === 'treinamentos' ? treinos : chamados)" class="fraco">Carregando…</p>

    <!-- ===================== TREINAMENTOS ===================== -->
    <template v-if="aba === 'treinamentos' && treinos">
      <p v-if="!ti.unidades" class="cartao">Nenhuma unidade {{ empresa ? 'desta empresa ' : '' }}na planilha de treinamentos de implantação.</p>
      <template v-else>
        <section class="grade-kpi" :class="{ atualizando: carregando }">
          <div class="cartao kpi destaque"><div class="rotulo">Unidades acompanhadas</div><div class="valor">{{ num(ti.unidades) }}</div>
            <div class="nota">{{ num(ti.ligadas_soc) }} ligadas ao SOC pelo CNPJ · {{ num(ti.empresas) }} empresas</div></div>
          <div class="cartao kpi"><div class="rotulo">Treinamentos realizados</div><div class="valor verde">{{ num(ti.realizados) }}</div>
            <div class="nota">de {{ num(ti.previstos) }} previstos ({{ pct(ti.realizados_pct) }})</div></div>
          <div class="cartao kpi"><div class="rotulo">Previstos e atrasados</div><div class="valor vermelho">{{ num(ti.atrasados) }}</div>
            <div class="nota">data prevista já passou, sem realização</div></div>
          <div class="cartao kpi"><div class="rotulo">Unidades com tudo realizado</div><div class="valor">{{ num(ti.unidades_completas) }}</div>
            <div class="nota">nenhum treinamento faltando</div></div>
        </section>

        <section class="cartao bloco" :class="{ atualizando: carregando }">
          <h2>Situação por módulo</h2>
          <p class="subtitulo">Realizado = tem data de realização . Atrasado = a data prevista já passou. "Não se aplica" fica fora da conta.</p>
          <div class="mods">
            <div v-for="m in treinos.por_modulo" :key="m.chave" class="mod">
              <span class="nome">{{ m.titulo }}</span>
              <div class="barra" role="img" :aria-label="`${m.titulo}: ${m.realizado} realizados, ${m.atrasado} atrasados, ${m.previsto} previstos`">
                <i v-if="m.realizado" class="ok" :style="{ width: largura(m, 'realizado') + '%' }">{{ m.realizado }}</i>
                <i v-if="m.atrasado" class="cr" :style="{ width: largura(m, 'atrasado') + '%' }">{{ m.atrasado }}</i>
                <i v-if="m.previsto" class="az" :style="{ width: largura(m, 'previsto') + '%' }">{{ m.previsto }}</i>
              </div>
              <span class="na">{{ m.nao_se_aplica ? `${m.nao_se_aplica} não se aplica` : '' }}</span>
            </div>
          </div>
          <div class="legenda"><span><i class="ok"></i>Realizado</span><span><i class="cr"></i>Previsto e atrasado</span><span><i class="az"></i>Previsto (no prazo ou sem data)</span></div>
        </section>

        <section class="cartao bloco" :class="{ atualizando: carregando }">
          <div class="barra-tabela">
            <div><h2>Por unidade</h2><p class="subtitulo">Clique na unidade para ver as datas e os responsáveis de cada módulo.</p></div>
            <div class="filtros">
              <select :value="route.query.mostrar || ''" @change="mudar({ mostrar: $event.target.value || undefined })" aria-label="Mostrar">
                <option value="">Todas as unidades</option>
                <option value="atraso">Com atraso</option>
                <option value="faltando">Com treinamento faltando</option>
              </select>
            </div>
          </div>
          <FiltroTabela :linhas="treinos.unidades" :colunas="colunasUnidades" v-slot="{ linhas: visiveis }">
            <div class="tabela-rolagem">
              <table class="tabela-azul">
                <thead><tr><th>Unidade</th><th>Empresa</th><th>Suporte</th><th>Treinamentos</th><th class="num">Faltam</th></tr></thead>
                <tbody>
                  <template v-for="u in visiveis.slice(0, limite)" :key="u.cnpj">
                    <tr class="clicavel" @click="aberta = aberta === u.cnpj ? '' : u.cnpj">
                      <td><b>{{ u.nome }}</b><span class="fraco detalhe">{{ [u.perfil, [u.cidade, u.estado].filter(Boolean).join('/')].filter((x) => x && x !== '-').join(' · ') }}</span></td>
                      <td>{{ u.empresas.join(', ') || 'Sem unidade no SOC com este CNPJ' }}
                        <span v-if="u.ligacao === 'ambígua'" class="aconferir" title="O CNPJ desta unidade está em várias empresas. Defina a empresa certa na aba de chamados, em &quot;Instituições sem empresa correspondente&quot;.">empresa a conferir</span></td>
                      <td>{{ u.responsavel }}</td>
                      <td class="chips"><span v-for="m in u.modulos" :key="m.chave" class="chip" :class="SITUACAO[m.situacao][1]"
                            :title="SITUACAO[m.situacao][2]">{{ SITUACAO[m.situacao][0] }} {{ m.titulo }}<template v-if="m.situacao !== 'REALIZADO' && m.data_prevista"> · {{ dataBr(m.data_prevista).slice(0, 5) }}</template></span></td>
                      <td class="num"><span v-if="!u.faltam" class="pill ok">0</span><b v-else>{{ u.faltam }}</b></td>
                    </tr>
                    <tr v-if="aberta === u.cnpj" class="detalhes">
                      <td colspan="5">
                        <FiltroTabela :linhas="u.modulos" :colunas="colunasDetalhe" :minimo="8" v-slot="{ linhas: modulos }">
                        <table>
                          <thead><tr><th>Módulo</th><th>Situação</th><th>Previsto para</th><th>Responsável previsto</th><th>Realizado em</th><th>Responsável</th></tr></thead>
                          <tbody>
                            <tr v-for="m in modulos" :key="m.chave">
                              <td>{{ m.titulo }}</td><td><span class="chip" :class="SITUACAO[m.situacao][1]">{{ SITUACAO[m.situacao][2] }}</span></td>
                              <td>{{ dataBr(m.data_prevista) }}</td><td>{{ m.responsavel_previsto }}</td>
                              <td>{{ dataBr(m.data_realizacao) }}<span v-if="m.data_realizacao && m.ano !== 2026" class="fraco"> (aba {{ m.ano }})</span></td>
                              <td>{{ m.responsavel_realizacao }}</td>
                            </tr>
                          </tbody>
                        </table>
                        </FiltroTabela>
                        <p class="fraco nota">CNPJ {{ u.cnpj }}<template v-if="u.unidades_soc.length"> · no SOC: {{ u.unidades_soc.map((x) => x.nome).join(', ') }}</template></p>
                      </td>
                    </tr>
                  </template>
                  <tr v-if="!treinos.unidades.length"><td colspan="5" class="fraco">Nenhuma unidade com esse filtro.</td></tr>
                </tbody>
              </table>
            </div>
            <button v-if="visiveis.length > limite" type="button" class="secundario mais" @click="limite += 50">Mostrar mais</button>
          </FiltroTabela>
          <p class="fraco nota">✓ realizado · ! previsto e atrasado (com a data prevista) · ○ previsto. Os "não se aplica" não aparecem.</p>
        </section>
      </template>
    </template>

    <!-- ===================== CHAMADOS ===================== -->
    <template v-if="aba === 'chamados' && chamados">
      <section class="grade-kpi" :class="{ atualizando: carregando }">
        <div class="cartao kpi destaque"><div class="rotulo">Chamados no período</div><div class="valor">{{ num(ci.chamados) }}</div>
          <div class="nota">média de {{ num(Math.round(ci.media_mes)) }} por mês</div></div>
        <div class="cartao kpi"><div class="rotulo">Tempo mediano de atendimento</div><div class="valor">{{ duracao(ci.tempo_mediano) }}</div>
          <div class="nota">metade dos chamados é resolvida em até esse tempo</div></div>
        <div class="cartao kpi"><div class="rotulo">Resolvidos no mesmo dia</div><div class="valor">{{ pct(ci.mesmo_dia_pct) }}</div>
          <div class="nota">abertos e encerrados na mesma data</div></div>
        <div class="cartao kpi"><div class="rotulo">Empresas atendidas</div><div class="valor">{{ num(ci.empresas) }}</div>
          <div class="nota"><template v-if="ci.sem_empresa">{{ num(ci.sem_empresa) }} chamados sem empresa ligada</template><template v-else>todos os chamados ligados a uma empresa</template></div></div>
      </section>
      <p class="demandas fraco">Demanda: <span v-for="d in chamados.demandas" :key="d.demanda">{{ d.demanda }} {{ pct(d.qtd / ci.chamados * 100) }}</span></p>

      <div class="duas bloco" :class="{ atualizando: carregando }">
        <section class="cartao">
          <h2>Chamados por mês</h2>
          <GraficoBarras :categorias="chamados.por_mes.map((m) => m.rotulo)" unidade="chamados"
                         :series="[{ nome: 'Chamados', cor: '#00558C', valores: chamados.por_mes.map((m) => m.chamados) }]" />
        </section>
        <section class="cartao">
          <h2>Categorias mais frequentes</h2>
          <div class="mods">
            <div v-for="c in chamados.categorias" :key="c.categoria" class="mod cat">
              <span class="nome">{{ c.categoria }}</span>
              <div class="barra"><i class="a1" :style="{ width: Math.max(8, c.qtd / maxCategoria * 100) + '%' }">{{ num(c.qtd) }}</i></div>
            </div>
          </div>
        </section>
      </div>

      <section v-if="chamados.por_empresa.length" class="cartao bloco">
        <h2>Por empresa</h2>
        <FiltroTabela :linhas="chamados.por_empresa" :colunas="colunasChamados" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem">
            <table class="tabela-azul">
              <thead><tr>
                <th>Empresa</th><th class="num">Chamados</th><th class="num">Por 100 vidas</th><th class="num">Tempo mediano</th><th>Categoria mais comum</th>
              </tr></thead>
              <tbody>
                <tr v-for="l in visiveis" :key="l.empresa_codigo">
                  <td><a href="#" @click.prevent="mudar({ empresa: l.empresa_codigo })">{{ l.empresa }}</a></td>
                  <td class="num numero">{{ num(l.chamados) }}</td>
                  <td class="num numero">{{ l.por_100_vidas === null ? '—' : l.por_100_vidas.toLocaleString('pt-BR', { maximumFractionDigits: 1 }) }}</td>
                  <td class="num numero">{{ duracao(l.tempo_mediano) }}</td><td>{{ l.categoria }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
        <p class="fraco nota">"Por 100 vidas" compara empresas de tamanhos diferentes (chamados ÷ funcionários não inativos × 100).</p>
      </section>

      <section v-if="!empresa && pendentes?.pendentes?.length" class="cartao bloco correspondencias">
        <h2>Instituições sem empresa correspondente</h2>
        <p class="subtitulo">O sistema liga sozinho a maioria dos nomes (pelo nome da unidade, pela aba de treinamentos e pela sigla da empresa).
          Estes ficaram com dúvida: diga uma vez a qual empresa cada um corresponde e daí em diante a ligação é automática. As empresas
          sugeridas aparecem no topo da lista. Nomes que não são clientes (ex.: clínicas parceiras) podem ser marcados como "Não é empresa cliente".</p>
        <FiltroTabela :linhas="pendentes.pendentes" :colunas="colunasPendentes" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem">
            <table>
              <thead><tr>
                <th>Nome na planilha</th><th>Onde aparece</th><th class="num">Chamados</th><th>Corresponde à empresa</th><th></th>
              </tr></thead>
              <tbody>
                <tr v-for="p in visiveis" :key="p.nome_busca">
                  <td>{{ p.nome }}</td><td class="fraco">{{ p.origem }}</td><td class="num numero">{{ p.chamados ? num(p.chamados) : '—' }}</td>
                  <td>
                    <Autocompletar :model-value="escolha[p.nome_busca] || ''" :opcoes="opcoesCorrespondente(p)" vazio="Escolha a empresa…" rotulo="Empresa correspondente"
                                   :desabilitado="!pode('implantacao', 'alteracao')" @update:model-value="(v) => (escolha[p.nome_busca] = v || undefined)" />
                  </td>
                  <td><button v-if="pode('implantacao', 'alteracao')" type="button" class="primario" :disabled="!escolha[p.nome_busca] || salvando === p.nome_busca" @click="definir(p)">Salvar</button></td>
                </tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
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
.abas { display: flex; gap: 4px; border-bottom: 1px solid var(--grade); margin-bottom: 16px; }
.abas button { border: none; border-bottom: 2px solid transparent; border-radius: 0; background: none; padding: 8px 12px; color: var(--texto-2); font-weight: 500; }
.abas button.ativa { border-bottom-color: var(--destaque); color: var(--texto); font-weight: 600; }
.bloco { margin-top: 16px; }
.atualizando { opacity: .6; transition: opacity .2s; }
.kpi.destaque { background: var(--marca); border-color: var(--destaque); }
.kpi.destaque .rotulo, .kpi.destaque .nota { color: rgba(255, 255, 255, .85); }
.kpi.destaque .valor { color: #fff; }
.valor.verde { color: var(--texto-087a08); } .valor.vermelho { color: var(--st-ocioso); }
.mods { display: flex; flex-direction: column; gap: 7px; margin-top: 8px; }
.mod { display: grid; grid-template-columns: minmax(150px, 230px) 1fr 120px; gap: 10px; align-items: center; font-size: 13px; }
.mod.cat { grid-template-columns: minmax(150px, 260px) 1fr; }
.barra { display: flex; height: 20px; border-radius: 6px; overflow: hidden; background: var(--superficie-2); }
.barra i { display: flex; align-items: center; justify-content: flex-end; padding-right: 6px; font-style: normal; font-size: 11px; font-weight: 700; color: #fff; min-width: 26px; }
.barra i.ok, .legenda i.ok { background: #1f9d45; } .barra i.cr, .legenda i.cr { background: #d64545; } .barra i.az, .legenda i.az { background: #7fa7c9; }
.barra i.a1 { background: var(--marca); min-width: 34px; }
.na { font-size: 12px; color: var(--texto-fraco); }
.legenda { display: flex; gap: 14px; flex-wrap: wrap; font-size: 12px; color: var(--texto-2); margin-top: 10px; }
.legenda i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; }
.barra-tabela { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: flex-start; margin-bottom: 12px; }
.chips { white-space: normal; }
.chip { display: inline-block; font-size: 12px; font-weight: 700; border-radius: 99px; padding: 1px 8px; margin: 2px 3px 2px 0; border: 1px solid; white-space: nowrap; }
.chip.ok { background: var(--fundo-e5f5e5); color: var(--texto-087a08); border-color: var(--borda-b9e3c3); } .chip.cr { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); border-color: var(--borda-f3c1c1); }
.chip.az { background: var(--fundo-eef4fa); color: var(--texto-3d6a92); border-color: var(--borda-c9dbeb); }
.pill.ok { background: var(--fundo-e5f5e5); color: var(--texto-087a08); font-weight: 700; font-size: 12px; border-radius: 99px; padding: 1px 9px; }
tr.clicavel { cursor: pointer; }
tr.detalhes > td { background: var(--superficie-2); }
tr.detalhes table { background: var(--superficie); font-size: 13px; }
.detalhe { display: block; font-size: 12px; }
.num { text-align: right; }
.nota { font-size: 12px; margin: 8px 0 0; }
.mais { margin-top: 10px; }
.tabela-rolagem { max-height: 75vh; }
.duas { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; }
@media (max-width: 1100px) { .duas { grid-template-columns: 1fr; } }
.demandas { font-size: 13px; margin: 10px 0 0; display: flex; gap: 14px; flex-wrap: wrap; }
.correspondencias { border: 1.5px solid var(--borda-f0c860); background: var(--fundo-fffaf0); }
.correspondencias select { max-width: 360px; }
.aconferir { display: inline-block; margin-left: 4px; font-size: 11px; font-weight: 700; color: var(--texto-8a5c00); background: var(--fundo-fff4d6); border-radius: 99px; padding: 0 7px; }
</style>
