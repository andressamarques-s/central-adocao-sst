<script setup>
import FiltroTabela from './FiltroTabela.vue'
// Comparativo de competências: a Contabilidade (só nomes) conferida com as contagens do SOC do mês da planilha e de outro mês.
// Nada é gravado: a planilha vai a cada análise.
import { computed, onMounted, ref, watch } from 'vue'
import { api, salvarArquivo } from '../api.js'
import Autocompletar from './Autocompletar.vue'
import ProgressoRelatorio from './ProgressoRelatorio.vue'
import { dataBr } from '../periodo.js'
import { pode } from '../sessao.js'

const MESES = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez']

const arquivo = ref(null)
const mesPlanilha = ref(new Date().toISOString().slice(0, 7))
const mesComparado = ref('')
const resultado = ref(null)
const analisando = ref(false)
const baixando = ref(false)
const erro = ref('')
const aba = ref('acompanhamento')
const limite = ref(50)
const ordem = ref({ campo: 'empresa', desc: false })

const empresas = ref([])
const excluir = ref([])
const excluidas = ref([])
onMounted(async () => {
  try { empresas.value = (await api.empresas({ semCarteira: true })).empresas } catch (e) { erro.value = e.message }
})
const rotuloEmpresa = (codigo) => empresas.value.find((e) => e.codigo === codigo)?.nome || codigo
const sigla = (codigo) => rotuloEmpresa(codigo).split(' - ')[0]
const disponiveis = computed(() => empresas.value.filter((e) => !excluir.value.includes(e.codigo)))
const excluirEmpresa = (codigo) => { if (codigo) excluir.value = [...excluir.value, codigo] }
const voltarEmpresa = (codigo) => { excluir.value = excluir.value.filter((c) => c !== codigo) }

const num = (v) => (v ?? 0).toLocaleString('pt-BR')
const sinal = (v) => (v > 0 ? `+${num(v)}` : v < 0 ? `−${num(-v)}` : '0')
const rotuloMes = (m) => (m ? m.slice(5) + '/' + m.slice(0, 4) : '')
const mesCurto = (m) => (m ? `${MESES[Number(m.slice(5)) - 1]}/${m.slice(2, 4)}` : '')
const dataHora = (iso) => (iso ? new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : 'sem registro')
const podeAnalisar = computed(() => arquivo.value && mesPlanilha.value && mesComparado.value && mesPlanilha.value !== mesComparado.value && !analisando.value)

function escolher(evento) {
  arquivo.value = evento.target.files[0] || null
  resultado.value = null
  erro.value = ''
}
function formulario() {
  const form = new FormData()
  form.append('arquivo', arquivo.value)
  return form
}
async function analisar() {
  analisando.value = true
  erro.value = ''
  limite.value = 50
  try {
    resultado.value = await api.compararCompetencias(formulario(), { a: mesPlanilha.value, b: mesComparado.value, excluir: excluir.value })
    excluidas.value = [...excluir.value]
    aba.value = 'acompanhamento'
  } catch (e) {
    resultado.value = null
    erro.value = e.message
  } finally {
    analisando.value = false
  }
}
async function baixar() {
  baixando.value = true
  erro.value = ''
  try {
    salvarArquivo(await api.baixarComparativo(formulario(), { a: resultado.value.a, b: resultado.value.b, excluir: excluidas.value }))
  } catch (e) {
    erro.value = e.message
  } finally {
    baixando.value = false
  }
}

// ra = mês da planilha; rb = mês comparado (as letras só existem aqui no código: a tela mostra os meses)
const t = computed(() => resultado.value?.totais)
const ra = computed(() => rotuloMes(resultado.value?.a))
const rb = computed(() => rotuloMes(resultado.value?.b))
const ca = computed(() => mesCurto(resultado.value?.a))
const cb = computed(() => mesCurto(resultado.value?.b))
const mesesDe = computed(() => `${ra.value.slice(0, 2)} para ${rb.value.slice(0, 2)}`)
const situacaoEmB = computed(() => ({ continua: `Continua cobrada em ${rb.value}`, inativo: 'Continua cobrada, já inativada', saiu: `Saiu da contagem de ${rb.value}`, repetido: 'Nome repetido (conferir)' }))

// A conta que fecha as vidas cobradas: o que muda nos nomes repetidos não entra em novos nem em saíram
const contaFecha = computed(() => {
  const x = t.value
  const ajuste = x.ajuste_repetidos
  return `${num(x.vidas_a)} + ${num(x.entraram)} novos − ${num(x.sairam)} saíram ${ajuste < 0 ? '−' : '+'} ${num(Math.abs(ajuste))} (nomes repetidos que mudaram de nº de cadastros) = ${num(x.vidas_b)}`
})

const abas = computed(() => resultado.value ? [
  { id: 'acompanhamento', rotulo: `Divergências Contabilidade × SOC de ${ra.value}`, n: resultado.value.acompanhamento.length },
  { id: 'entraram', rotulo: 'Novos na contagem', n: resultado.value.entraram.length },
  { id: 'sairam', rotulo: 'Saíram da contagem', n: resultado.value.sairam.length },
  { id: 'inativados', rotulo: 'Inativados (ainda cobrados)', n: resultado.value.inativados.length },
  { id: 'repetidos', rotulo: 'Nomes repetidos', n: resultado.value.repetidos.length },
] : [])
const explicacao = computed(() => ({
  acompanhamento: `Pessoas ativas no SOC de ${ra.value} que a Contabilidade não informou (sem retorno ou exame avulso) e o que aconteceu com elas na contagem do SOC de ${rb.value}.`,
  entraram: `Estão na contagem do SOC de ${rb.value} e não estavam na de ${ra.value}. Quem foi admitido depois do fechamento de ${ra.value} aparece aqui.`,
  sairam: `Estavam na contagem do SOC de ${ra.value} e não estão na de ${rb.value}.`,
  inativados: `Continuam sendo cobrados na contagem do SOC de ${rb.value}, mas já constam como inativos (estavam ativos em ${ra.value}). Não são saídas da contagem.`,
  repetidos: 'Mesmo nome em mais de um cadastro. Pode ser duas pessoas diferentes com o mesmo nome (homônimos) ou a mesma pessoa cadastrada duas vezes. O sistema não consegue distinguir, então estas pessoas ficam de fora de entradas, saídas e divergências resolvidas. Confira no SOC.',
}[aba.value]))
const listaAba = computed(() => (resultado.value ? resultado.value[aba.value] : []))
// Busca e filtros (components/FiltroTabela.vue); mudar de aba limpa
const filtro = ref({ busca: '', valores: {} })
watch(aba, () => { filtro.value = { busca: '', valores: {} } })
watch(filtro, () => { limite.value = 50 })
// Os títulos mudam conforme a aba ("Empresa(s)" e "Colaborador" em umas); `titulo` lista os textos aceitos
const COLUNAS_PESSOA = computed(() => [
  { rotulo: 'Empresa', titulo: ['Empresa', 'Empresa(s)'], valor: (d) => d.empresa },
  { rotulo: 'Unidade', valor: (d) => d.unidade },
  { rotulo: 'Nome', titulo: ['Nome', 'Colaborador'], valor: (d) => d.nome },
  { rotulo: `Cadastros em ${ra.value}`, valor: (d) => d.em_a, tipo: 'num', semBusca: true },
  { rotulo: `Cadastros em ${rb.value}`, valor: (d) => d.em_b, tipo: 'num', semBusca: true },
  { rotulo: 'Tipo de divergência', titulo: `Divergência em ${ra.value}`, valor: (d) => d.tipo, lista: true },
  { rotulo: 'Situação depois', titulo: `Situação em ${rb.value}`, valor: (d) => situacaoEmB.value[d.situacao_b], lista: true },
  { rotulo: 'Data da inativação', valor: (d) => d.inativacao, tipo: 'data' },
])

// Por empresa: ordenação por clique, grupos de colunas e uma dica em cada título
function ordenar(campo) {
  ordem.value = { campo, desc: ordem.value.campo === campo ? !ordem.value.desc : false }
}
const porEmpresa = computed(() => {
  const { campo, desc } = ordem.value
  const lista = [...(resultado.value?.por_empresa || [])]
  lista.sort((x, y) => (typeof x[campo] === 'string' ? x[campo].localeCompare(y[campo], 'pt-BR') : x[campo] - y[campo]) * (desc ? -1 : 1))
  return lista
})
const seta = (campo) => (ordem.value.campo === campo ? (ordem.value.desc ? ' ▼' : ' ▲') : '')
const GRUPOS = computed(() => [
  { titulo: 'Vidas cobradas no SOC', colunas: [
    { campo: 'vidas_a', rotulo: ca.value, dica: `Vidas cobradas no SOC em ${ra.value}` },
    { campo: 'vidas_b', rotulo: cb.value, dica: `Vidas cobradas no SOC em ${rb.value}` },
    { campo: 'diferenca', rotulo: 'Dif.', dica: `Diferença entre ${rb.value} e ${ra.value}` }] },
  { titulo: `Divergências Contabilidade × SOC de ${ra.value}`, colunas: [
    { campo: 'divergencias_a', rotulo: 'Total', dica: 'Total = Continuam + Inativadas + Saíram + Repetidos' },
    { campo: 'continuam_em_b', rotulo: 'Continuam', dica: `Continuam cobradas na contagem do SOC de ${rb.value}` },
    { campo: 'inativas_em_b', rotulo: 'Inativadas', dica: 'Continuam cobradas, mas já foram inativadas' },
    { campo: 'saiu_em_b', rotulo: 'Saíram', dica: 'Subconjunto dos que saíram da contagem na Movimentação'
      + (t.value.saiu_em_b_repetidas ? ` (exceto ${num(t.value.saiu_em_b_repetidas)} com nome repetido, que a Movimentação deixa de fora)` : '') },
    { campo: 'repetidas_em_b', rotulo: 'Repetidos', dica: 'Divergências com nome repetido' }] },
  { titulo: 'Movimentação entre os períodos', colunas: [
    { campo: 'entraram', rotulo: 'Novos', dica: `Novos na contagem do SOC de ${rb.value}` },
    { campo: 'sairam', rotulo: 'Saíram', dica: `Saíram da contagem do SOC de ${rb.value}` },
    { campo: 'inativados', rotulo: 'Inativ.', dica: `Inativados que continuam cobrados em ${rb.value}: não são saídas` },
    { campo: 'ajuste', rotulo: 'Ajuste', dica: `Efeito dos nomes repetidos (e, em poucos casos, de quem trocou de empresa) nas vidas cobradas. ${ca.value} + Novos − Saíram + Ajuste = ${cb.value}` }] },
])
// Filtro por empresa: uma coluna para cada título da tabela (os mesmos de GRUPOS)
const COLUNAS_EMPRESA = computed(() => [
  { rotulo: 'Empresa', valor: (e) => e.empresa },
  ...GRUPOS.value.flatMap((g) => g.colunas.map((c) => (
    { rotulo: `${g.titulo} · ${c.rotulo}`, titulo: c.rotulo, valor: (e) => e[c.campo], tipo: 'num', semBusca: true }))),
])

</script>

<template>
  <section class="cartao envio-cartao">
    <h2>Comparar competências</h2>
    <p class="subtitulo">Compara a Contabilidade com a contagem do SOC do mês da planilha e com a de outro mês. Nada fica guardado.</p>
    <div class="envio">
      <label class="arquivo"><span class="fraco">Planilha da Contabilidade (só nomes)</span><input type="file" accept=".xlsx,.xlsm,.csv" @change="escolher" /></label>
      <label><span class="fraco">Mês da planilha</span><input v-model="mesPlanilha" type="month" /></label>
      <label><span class="fraco">Mês comparado</span><input v-model="mesComparado" type="month" /></label>
      <button type="button" class="primario" :disabled="!podeAnalisar" @click="analisar">{{ analisando ? 'Comparando…' : 'Comparar' }}</button>
    </div>
    <p v-if="mesPlanilha && mesComparado && mesPlanilha === mesComparado" class="fraco">O mês comparado precisa ser diferente do mês da planilha.</p>
    <div class="excluir">
      <span class="fraco">Empresas fora desta análise:</span>
      <Autocompletar :model-value="''" :opcoes="disponiveis" vazio="Escolha uma empresa para ignorar" rotulo="Empresa" @update:model-value="excluirEmpresa" />
      <span v-for="c in excluir" :key="c" class="etiqueta">{{ rotuloEmpresa(c) }}
        <button type="button" class="fantasma" :aria-label="`Voltar ${rotuloEmpresa(c)} à análise`" @click="voltarEmpresa(c)">✕</button></span>
    </div>
  </section>

  <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
  <ProgressoRelatorio :ativo="analisando || baixando" :texto="analisando ? 'Comparando as contagens…' : 'Gerando o relatório…'" />

  <template v-if="resultado">
    <h2 class="titulo-resultado">Vidas cobradas: {{ ra }} → {{ rb }}</h2>
    <p class="subtitulo">Contabilidade de {{ ra }} conferida com as contagens do SOC de {{ ra }} e {{ rb }}</p>
    <div class="aviso avisos">
      <p>A planilha da Contabilidade é de {{ ra }}. Quem foi admitido depois dela aparece como novo na contagem do SOC de {{ rb }}.</p>
      <p>Contagem do SOC de {{ ra }} atualizada em {{ dataHora(resultado.sincronizacao[resultado.a]) }}. Contagem do SOC de {{ rb }} atualizada em {{ dataHora(resultado.sincronizacao[resultado.b]) }}.</p>
      <p v-if="resultado.b_em_andamento" class="alerta">A contagem do SOC de {{ rb }} ainda está em andamento (fecha em 25/{{ rb }}): pode estar incompleta.</p>
      <p v-if="excluidas.length">Empresas fora desta análise:
        <template v-for="(c, i) in excluidas" :key="c"><abbr :title="rotuloEmpresa(c)">{{ sigla(c) }}</abbr>{{ i < excluidas.length - 1 ? ', ' : '' }}</template>.</p>
    </div>

    <div class="grade-kpi kpis">
      <div class="cartao kpi"><div class="rotulo">Vidas cobradas no SOC em {{ ra }}</div><div class="valor">{{ num(t.vidas_a) }}</div><div class="nota">Contabilidade: {{ num(t.planilha) }} nomes</div></div>
      <div class="cartao kpi"><div class="rotulo">Vidas cobradas no SOC em {{ rb }}</div><div class="valor">{{ num(t.vidas_b) }}</div><div class="nota">{{ sinal(t.diferenca) }} em relação a {{ ra }}</div></div>
      <div class="cartao kpi"><div class="rotulo">Movimentação de {{ mesesDe }}</div><div class="valor destaque-mov">{{ num(t.entraram) }} novos · {{ num(t.sairam) }} saíram</div></div>
      <div class="cartao kpi divergem"><div class="rotulo">Divergências Contabilidade × SOC de {{ ra }}</div><div class="valor">{{ num(t.divergencias_a) }}</div></div>
    </div>
    <p class="conta"><b>{{ contaFecha }}.</b></p>
    <div class="acoes">
      <button v-if="pode('vidas', 'exportar')" type="button" class="primario" :disabled="baixando" @click="baixar">{{ baixando ? 'Gerando…' : 'Baixar relatório (Excel)' }}</button>
    </div>
    <details class="mais-info">
      <summary>Notas e como ler</summary>
      <p>{{ num(t.inativados) }} inativados (ainda cobrados) · {{ num(t.repetidos) }} nomes repetidos (conferir): não entram nem saem da contagem.</p>
      <p>{{ num(t.repetidas_em_b) }} divergências têm nome repetido pela regra da Conciliação ({{ num(t.repetidas_nomes) }} nomes). Pela regra ampla, que olha qualquer nome com mais de um cadastro em {{ ra }} ou {{ rb }}, seriam {{ num(t.repetidas_amplo) }} pessoas.</p>
      <ol class="blocos">
        <li><b>Contabilidade × SOC de {{ ra }}</b>: conciliação normal ({{ num(resultado.totais_a.conferem) }} conferem, {{ num(t.divergencias_a) }} divergências).</li>
        <li><b>Contabilidade × SOC de {{ rb }}</b>: só uma foto, sem exame e sem ação recomendada ({{ num(resultado.totais_b.conferem) }} conferem).</li>
        <li><b>Movimentação de {{ mesesDe }}</b>: SOC × SOC.</li>
        <li><b>O que aconteceu em {{ rb }} com as divergências de {{ ra }}</b>: aba "Divergências".</li>
      </ol>
    </details>

    <section class="cartao bloco">
      <h2>Por empresa</h2>
      <p class="subtitulo">Clique no título da coluna para ordenar.</p>
      <FiltroTabela :linhas="porEmpresa" :colunas="COLUNAS_EMPRESA" v-slot="{ linhas: visiveis }">
        <div class="tabela-rolagem alta">
          <table class="tabela-azul">
            <thead>
              <tr class="faixa">
                <th class="fixa"></th>
                <th v-for="g in GRUPOS" :key="g.titulo" :colspan="g.colunas.length" class="grupo inicio">{{ g.titulo }}</th>
              </tr>
              <tr>
                <th class="fixa ordenavel" title="Empresa" @click="ordenar('empresa')">Empresa{{ seta('empresa') }}</th>
                <template v-for="g in GRUPOS" :key="g.titulo">
                  <th v-for="(c, i) in g.colunas" :key="c.campo" class="num ordenavel" :class="{ inicio: i === 0 }" :title="c.dica" @click="ordenar(c.campo)">{{ c.rotulo }}{{ seta(c.campo) }}</th>
                </template>
              </tr>
            </thead>
            <tbody>
              <tr v-for="e in visiveis" :key="e.empresa">
                <td class="fixa">{{ e.empresa }}</td>
                <td class="num numero inicio">{{ num(e.vidas_a) }}</td><td class="num numero">{{ num(e.vidas_b) }}</td><td class="num numero">{{ sinal(e.diferenca) }}</td>
                <td class="num numero inicio">{{ num(e.divergencias_a) }}</td><td class="num numero">{{ num(e.continuam_em_b) }}</td><td class="num numero">{{ num(e.inativas_em_b) }}</td>
                <td class="num numero">{{ num(e.saiu_em_b) }}</td><td class="num numero">{{ num(e.repetidas_em_b) }}</td>
                <td class="num numero inicio">{{ num(e.entraram) }}</td><td class="num numero">{{ num(e.sairam) }}</td><td class="num numero">{{ num(e.inativados) }}</td><td class="num numero">{{ sinal(e.ajuste) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </FiltroTabela>
      <p class="legenda-tabela">
        <b>Divergências:</b> Total = Continuam + Inativadas + Saíram + Repetidos. Continuam = continuam cobradas em {{ rb }}; Inativadas = continuam cobradas, mas já foram inativadas; Repetidos = nome repetido.<br />
        <b>Movimentação:</b> {{ ca }} + Novos − Saíram + Ajuste = {{ cb }}. Inativ. = inativados que continuam cobrados (não são saídas). Ajuste = efeito dos nomes repetidos (e, em poucos casos, de quem trocou de empresa).<br />
        "Saíram" nas divergências é parte dos que saíram na movimentação (exceto nomes repetidos, que a movimentação deixa de fora).
      </p>
    </section>

    <section class="cartao bloco">
      <h2>Detalhe nominal</h2>
      <div class="abas" role="tablist">
        <button v-for="x in abas" :key="x.id" type="button" role="tab" :aria-selected="aba === x.id" :class="{ ativa: aba === x.id }" @click="aba = x.id; limite = 50">
          {{ x.rotulo }} <b>{{ num(x.n) }}</b><span v-if="x.id === 'repetidos'" class="ajuda" title="Homônimo = pessoas diferentes com o mesmo nome." aria-label="Homônimo = pessoas diferentes com o mesmo nome.">*</span></button>
      </div>
      <p v-if="aba !== 'acompanhamento'" class="explica">{{ explicacao }}</p>

      <div v-if="aba === 'acompanhamento'" class="quebra">
        <p class="titulo-quebra">O que aconteceu em {{ rb }} com as divergências de {{ ra }}:</p>
        <ul class="linhas">
          <li>{{ num(t.continuam_em_b) }} continuam cobradas na contagem do SOC de {{ rb }}</li>
          <li>{{ num(t.inativas_em_b) }} continuam cobradas, mas já foram inativadas</li>
          <li>{{ num(t.saiu_em_b) }} saíram da contagem do SOC de {{ rb }}</li>
          <li>{{ num(t.repetidas_em_b) }} com nome repetido</li>
          <li><b>Total: {{ num(t.divergencias_a) }}</b> ({{ num(t.divergencias_sem_retorno) }} sem retorno + {{ num(t.divergencias_avulso) }} exame avulso)</li>
        </ul>
      </div>

      <FiltroTabela v-model:estado="filtro" :linhas="listaAba" :colunas="COLUNAS_PESSOA" v-slot="{ linhas: visiveis }">
        <div v-if="listaAba.length" class="tabela-rolagem alta">
          <table v-if="aba === 'repetidos'">
            <thead><tr><th>Empresa(s)</th><th>Nome</th><th class="num">Cadastros em {{ ra }}</th><th class="num">Cadastros em {{ rb }}</th></tr></thead>
            <tbody><tr v-for="(d, i) in visiveis.slice(0, limite)" :key="i"><td>{{ d.empresa }}</td><td><b>{{ d.nome }}</b></td><td class="num">{{ d.em_a }}</td><td class="num">{{ d.em_b }}</td></tr></tbody>
          </table>
          <table v-else>
            <thead><tr><th>Empresa</th><th>Unidade</th><th>Colaborador</th>
              <template v-if="aba === 'acompanhamento'"><th>Divergência em {{ ra }}</th><th>Situação em {{ rb }}</th></template>
              <th v-else-if="aba === 'inativados'">Data da inativação</th></tr></thead>
            <tbody>
              <tr v-for="(d, i) in visiveis.slice(0, limite)" :key="i">
                <td>{{ d.empresa }}</td><td>{{ d.unidade }}</td><td><b>{{ d.nome }}</b></td>
                <template v-if="aba === 'acompanhamento'"><td>{{ d.tipo }}</td><td>{{ situacaoEmB[d.situacao_b] }}</td></template>
                <td v-else-if="aba === 'inativados'">{{ d.inativacao ? dataBr(d.inativacao) : '-' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="fraco">Nenhum registro.</p>
        <button v-if="visiveis.length > limite" type="button" class="secundario mais" @click="limite += 50">Mostrar mais</button>
      </FiltroTabela>
    </section>
  </template>
</template>

<style scoped>
.envio { display: flex; gap: 14px; align-items: flex-end; flex-wrap: wrap; }
.envio label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.excluir { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 12px; font-size: 13px; }
.etiqueta { display: inline-flex; align-items: center; gap: 4px; background: var(--superficie-2); border-radius: 999px; padding: 3px 4px 3px 10px; }
.titulo-resultado { margin: 16px 0 2px; font-size: 18px; }
.aviso { background: var(--superficie-2); border-radius: 10px; padding: 9px 12px; font-size: 13px; margin: 0 0 12px; }
.aviso.alerta, .avisos .alerta { color: var(--texto-b42318); }
.avisos p { margin: 2px 0; }
.conta { margin: 12px 0 0; font-size: 13px; color: var(--texto-2); }
.mais-info { margin-top: 10px; font-size: 13px; color: var(--texto-2); }
.mais-info summary { cursor: pointer; color: var(--destaque); font-weight: 600; }
.mais-info p { margin: 8px 0 0; }
.titulo-quebra { margin: 0 0 6px; font-size: 13.5px; font-weight: 600; }
.kpis { margin-top: 4px; }
.kpi.divergem { border-left: 4px solid #d03b3b; }
.destaque-mov { font-size: 1.35rem; }
.acoes { display: flex; gap: 10px; margin-top: 12px; }
.bloco { margin-top: 16px; }
.blocos { margin: 8px 0 0; padding-left: 20px; font-size: 13.5px; display: grid; gap: 6px; color: var(--texto-2); }
.num { text-align: right; }
.ordenavel { cursor: pointer; user-select: none; }
.grupo { text-align: center; }
th.inicio { border-left: 2px solid rgba(255, 255, 255, .75); }
td.inicio { border-left: 2px solid var(--borda-8fb0c8); }
th.fixa, td.fixa { position: sticky; left: 0; z-index: 1; background: var(--superficie); min-width: 220px; max-width: 280px; }
thead th.fixa { background: var(--marca); z-index: 3; }
.abas { display: flex; gap: 6px; flex-wrap: wrap; margin: 12px 0 8px; border-bottom: 1px solid var(--grade); }
.abas button { background: none; border: 0; border-bottom: 3px solid transparent; border-radius: 0; padding: 8px 12px; cursor: pointer; color: var(--texto-2); }
.abas button.ativa { border-bottom-color: var(--destaque); color: var(--destaque); font-weight: 700; }
.explica { background: var(--superficie-2); border-radius: 10px; padding: 9px 12px; font-size: 12.8px; color: var(--texto-2); margin: 0 0 12px; }
.quebra { margin: 0 0 12px; }
.linhas { list-style: none; margin: 0 0 8px; padding: 0; font-size: 13.5px; display: grid; gap: 3px; }
.ajuda { display: inline-grid; place-items: center; width: 16px; height: 16px; margin-left: 5px; border-radius: 50%; background: var(--superficie-2); font-size: 11px; cursor: help; }
abbr { text-decoration: underline dotted; cursor: help; }
.mais { margin-top: 10px; }
.legenda-tabela { margin: 10px 0 0; font-size: 12px; line-height: 1.5; color: var(--texto-2); }
</style>
