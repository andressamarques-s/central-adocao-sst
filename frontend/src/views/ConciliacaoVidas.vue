<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
// Conciliação de vidas: SOC x planilha da Contabilidade (por nome), pelo cadastro atual e pela contagem do mês. A planilha não fica guardada.
import { computed, onMounted, ref, watch } from 'vue'
import { api, salvarArquivo } from '../api.js'
import Autocompletar from '../components/Autocompletar.vue'
import GraficoPizza from '../components/GraficoPizza.vue'
import EmailsConciliacao from '../components/EmailsConciliacao.vue'
import ProgressoRelatorio from '../components/ProgressoRelatorio.vue'
import ComparativoCompetencias from '../components/ComparativoCompetencias.vue'
import { dataBr } from '../periodo.js'
import { pode } from '../sessao.js'

const SITUACOES = ['Ativo', 'Afastado', 'Férias', 'Pendente']
const METODOS = {
  cadastro: { rotulo: 'Cadastro atual', texto: 'Quem está ativo no SOC hoje (a mesma lista da tela Vidas ativas).' },
  contagem: { rotulo: 'Contagem do mês', texto: 'A foto que o SOC usa para faturar: inclui quem saiu perto da contagem e não inclui quem entrou depois.' },
}
const COR = { conferem: '#0ca30c', avisar: '#d03b3b', ja_inativas: '#8a8f98', avulso: '#fab219' }
const mesAtual = new Date().toISOString().slice(0, 7)

const modo = ref('mes')   // 'mes' = análise do mês; 'comparar' = comparativo de competências
const arquivo = ref(null)
const competencia = ref(mesAtual)
const situacoes = ref([...SITUACOES])
const resultado = ref(null)
const metodo = ref('cadastro')
const aba = ref('avisar')
const analisando = ref(false)
const baixando = ref('')
const erro = ref('')
const limite = ref(50)
const avisoDownload = ref('')   // ex.: empresas cujo CPF não veio do SOC
const emailAberto = ref(false)

const num = (v) => (v ?? 0).toLocaleString('pt-BR')
const sinal = (v) => (v > 0 ? `+${num(v)}` : v < 0 ? `−${num(-v)}` : '0')
const pct = (parte, total) => (total ? Math.round((parte / total) * 1000) / 10 : 0).toLocaleString('pt-BR') + '%'
const rotuloMes = (m) => (m ? m.slice(5) + '/' + m.slice(0, 4) : '')

// Empresas que a Contabilidade não registra: ficam fora da análise (escolha a cada análise, nada é gravado)
const empresas = ref([])
const excluir = ref([])
const excluidas = ref([])   // as que valeram na última análise, para o aviso do resultado
onMounted(async () => {
  try { empresas.value = (await api.empresas({ semCarteira: true })).empresas } catch (e) { erro.value = e.message }
})
const rotuloEmpresa = (codigo) => empresas.value.find((e) => e.codigo === codigo)?.nome || codigo
const disponiveis = computed(() => empresas.value.filter((e) => !excluir.value.includes(e.codigo)))
function excluirEmpresa(codigo) { if (codigo) excluir.value = [...excluir.value, codigo] }
function voltarEmpresa(codigo) { excluir.value = excluir.value.filter((c) => c !== codigo) }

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
    resultado.value = await api.conciliarVidas(formulario(), { mes: competencia.value, situacoes: situacoes.value, excluir: excluir.value })
    excluidas.value = [...excluir.value]
    if (!resultado.value.metodos[metodo.value]) metodo.value = 'cadastro'
    aba.value = 'avisar'
  } catch (e) {
    resultado.value = null
    erro.value = e.message
  } finally {
    analisando.value = false
  }
}
async function baixar(formato) {
  baixando.value = formato
  erro.value = ''
  avisoDownload.value = ''
  try {
    const baixado = await api.baixarConciliacao(formulario(), { mes: competencia.value, metodo: metodo.value, situacoes: situacoes.value, excluir: excluidas.value, formato })
    salvarArquivo(baixado)
    avisoDownload.value = baixado.aviso
  } catch (e) {
    erro.value = e.message
  } finally {
    baixando.value = ''
  }
}
function trocar(nome) {
  aba.value = nome
  limite.value = 50
  limparFiltros()
}

const atual = computed(() => resultado.value?.metodos[metodo.value])
const totais = computed(() => atual.value?.totais)
const divergem = computed(() => (totais.value ? totais.value.avisar + totais.value.avulso : 0))
const entre = computed(() => resultado.value?.entre_metodos)
const fatias = computed(() => totais.value && [
  { nome: 'Conferem com a planilha', valor: totais.value.conferem, cor: COR.conferem },
  { nome: 'Serão inativadas', valor: totais.value.avisar_serao_inativadas, cor: COR.avisar },
  { nome: 'Já inativas, ainda cobradas', valor: totais.value.avisar_ja_inativas, cor: COR.ja_inativas },
  { nome: 'Exame no mês: faturar avulso', valor: totais.value.avulso, cor: COR.avulso },
])
// Abas principais (o que vai para os RHs) e o grupo recolhido "Auditoria" (conferência interna)
const abasPrincipais = computed(() => atual.value ? [
  { id: 'avisar', rotulo: 'Serão inativadas', n: totais.value.avisar_serao_inativadas },
  { id: 'ja_inativas', rotulo: 'Já inativas, ainda cobradas', n: totais.value.avisar_ja_inativas },
  { id: 'avulso', rotulo: 'Faturar exame avulso', n: atual.value.avulso.length },
  { id: 'inversos', rotulo: 'Na planilha, fora do SOC', n: atual.value.inversos.length, nota: 'sentido inverso, análise separada' },
] : [])
const abasAuditoria = computed(() => {
  if (!atual.value) return []
  const lista = [
    { id: 'inativados', rotulo: 'Inativados na competência', n: atual.value.inativados.length },
    { id: 'ativos_fora_contagem', rotulo: 'Ativas no SOC, fora da contagem', n: (atual.value.ativos_fora_contagem || []).length },
    { id: 'grafia_parecida', rotulo: 'Grafia parecida', n: (atual.value.grafia_parecida || []).length },
    { id: 'inativos_fora', rotulo: 'Inativos fora da competência', n: atual.value.inativos_fora.length },
    { id: 'fora_janela', rotulo: 'Fora da janela do SOC', n: atual.value.fora_janela.length },
  ]
  if (entre.value) lista.push({ id: 'entre', rotulo: 'Cadastro × Contagem', n: entre.value.so_cadastro.length + entre.value.so_contagem.length })
  return lista
})
const naAuditoria = computed(() => abasAuditoria.value.some((a) => a.id === aba.value))

// Integridade: a planilha inteira precisa estar explicada (conferem + sem par no SOC)
const semParNoSoc = computed(() => atual.value ? atual.value.inversos.length + atual.value.inativos_fora.length + atual.value.fora_janela.length + (atual.value.ativos_fora_contagem || []).length : 0)
const naoClassificadas = computed(() => totais.value ? totais.value.contabilidade - totais.value.conferem - semParNoSoc.value : 0)
const comExame = computed(() => atual.value?.avulso.length ?? 0)

// Busca e filtros do detalhe (components/FiltroTabela.vue); mudar de aba limpa
const filtro = ref({ busca: '', valores: {} })
const lista = ref([]) // o que o filtro deixou passar
watch(filtro, () => { limite.value = 50 })
function limparFiltros() { filtro.value = { busca: '', valores: {} } }
// Os títulos mudam de aba para aba: `titulo` lista os textos que cada coluna aceita
const COLUNAS_PESSOA = [
  { rotulo: 'Empresa', titulo: ['Empresa', 'Associação', 'Empresa na planilha'], valor: (d) => d.empresa },
  { rotulo: 'Unidade', valor: (d) => d.unidade },
  { rotulo: 'Nome', titulo: ['Colaborador', 'Nome na planilha'], valor: (d) => d.nome },
  { rotulo: 'Nome no SOC', valor: (d) => d.nome_soc },
  { rotulo: 'Nome na Contabilidade', valor: (d) => d.nome_contabilidade },
  { rotulo: 'Semelhança', valor: (d) => (d.semelhanca == null ? null : Math.round(d.semelhanca * 100)), tipo: 'num', semBusca: true },
  { rotulo: 'Admissão', valor: (d) => d.admissao, tipo: 'data' },
  { rotulo: 'Situação no SOC', titulo: ['Cadastro no SOC', 'Situação na contagem'], valor: (d) => d.situacao, lista: true },
  { rotulo: 'Último exame', valor: (d) => d.ultimo_exame, tipo: 'data' },
  { rotulo: 'Exame na competência', valor: (d) => d.exame_competencia, tipo: 'data' },
  { rotulo: 'Ação', valor: (d) => (d.grupo === 'a' ? 'Manter ativa' : 'Cobrar exame e inativar'), lista: true },
  { rotulo: 'Data da inativação', valor: (d) => d.inativacao, tipo: 'data' },
  { rotulo: 'Aba da planilha', titulo: 'Aba', valor: (d) => d.aba, lista: true },
  { rotulo: 'Observação', valor: (d) => d.observacao },
]
const COLUNAS_EMPRESA = [
  { rotulo: 'Empresa', valor: (e) => e.empresa },
  { rotulo: 'Vidas cobradas', valor: (e) => e.vidas, tipo: 'num', semBusca: true },
  { rotulo: 'Conferem', valor: (e) => e.conferem, tipo: 'num', semBusca: true },
  { rotulo: 'Divergências', valor: (e) => e.avisar, tipo: 'num', semBusca: true },
  { rotulo: 'Exame avulso', valor: (e) => e.avulso, tipo: 'num', semBusca: true },
  { rotulo: '% que confere', valor: (e) => (e.vidas ? Math.round((e.conferem / e.vidas) * 100) : 0), tipo: 'num', semBusca: true },
]
const explicacao = {
  avisar: 'Cobradas no SOC, fora da planilha e sem exame na competência. Avisar a instituição: serão inativadas, salvo justificativa contratual.',
  ja_inativas: 'Fora da planilha e sem exame, mas já inativas no SOC. Ainda são cobradas nesta competência: não há o que inativar.',
  avulso: 'Vida não informada pela Contabilidade, com exame prestado no SOC. Estão ativas no SOC e fora da planilha, mas fizeram exame na competência: a vida não é cobrada como vida mensal nesta competência, cobra-se só o exame, de forma pontual. Pelo tipo do exame mais recente, a vida é mantida ativa (Admissional, Periódico, Retorno ao trabalho, Monitoração pontual) ou o exame é cobrado e a vida inativada (os demais tipos). Se a vida permanecer ativa na próxima competência, ela passa a ser cobrada pelo SOC.',
  inativados: 'Vida válida (Contabilidade x SOC) e inativada dentro da competência. Já estão inativados no SOC, mas estiveram ativos em algum dia da competência: a empresa cliente os mantém na planilha da Contabilidade. Conferem com a planilha; a data da inativação mostra até quando foram vida.',
  inversos: 'Estão na planilha da Contabilidade e não foram encontrados no SOC. Conferir grafia do nome. Fora do escopo principal.',
  inativos_fora: 'Estão na planilha da Contabilidade e constam como inativos no SOC, mas não estão nas vidas listadas. A observação diz se a inativação foi antes, dentro ou depois do período da competência (25 a 25). Datas "aproximadas" vêm da última alteração do cadastro e podem ser bem anteriores à inativação real.',
  fora_janela: 'Estão na planilha da Contabilidade e foram admitidos no SOC depois do fechamento da contagem (dia 25): entram só na competência seguinte.',
  ativos_fora_contagem: 'Estão na planilha da Contabilidade e têm cadastro ATIVO no SOC, mas não entraram na contagem do mês. Quem tem mais de um cadastro e um deles está ativo está ativa, não inativa. A observação mostra o cadastro ativo (empresa, unidade e admissão). Perguntar ao SOC por que ficaram fora da contagem.',
  grafia_parecida: 'Nomes quase iguais (até 2 letras de diferença, 95% de semelhança ou mais) na Contabilidade e no SOC: tratados como a mesma pessoa e contados em "Conferem". Só entram pares únicos (se houver dois nomes parecidos, nenhum é juntado). Revise os pares: uma letra pode ser de outra pessoa.',
  entre: 'Diferença entre medir pelo cadastro de hoje e pela contagem do mês, com o motivo de cada caso.',
}
// "avisar" e "ja_inativas" são as duas partes da mesma lista do servidor
const listaCompleta = computed(() => {
  if (!atual.value || aba.value === 'entre') return []
  if (aba.value === 'avisar') return atual.value.avisar.filter((d) => !d.ja_inativa)
  if (aba.value === 'ja_inativas') return atual.value.avisar.filter((d) => d.ja_inativa)
  return atual.value[aba.value]
})
const totalAba = computed(() => (aba.value === 'entre' && entre.value ? Math.max(entre.value.so_cadastro.length, entre.value.so_contagem.length) : lista.value.length))
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>Conciliação de vidas</h1>
        <p class="subtitulo">Descubra quem o SOC conta como vida e a Contabilidade não informou.</p>
      </div>
      <router-link to="/vidas">← Voltar a Vidas ativas</router-link>
    </div>

    <div class="segmentado modo" role="radiogroup" aria-label="Tipo de análise">
      <button type="button" role="radio" :aria-checked="modo === 'mes'" :class="{ ativa: modo === 'mes' }" @click="modo = 'mes'">Análise do mês</button>
      <button type="button" role="radio" :aria-checked="modo === 'comparar'" :class="{ ativa: modo === 'comparar' }" @click="modo = 'comparar'">Comparar competências</button>
    </div>
    <ComparativoCompetencias v-if="modo === 'comparar'" />
    <template v-else>
    <ol class="passos">
      <li><b>1</b> Envie a planilha da Contabilidade</li>
      <li><b>2</b> Veja quantas vidas conferem e quantas divergem</li>
      <li><b>3</b> Baixe o relatório ou as planilhas para cada associação</li>
    </ol>

    <section class="cartao envio-cartao">
      <h2>Planilha da Contabilidade</h2>
      <p class="subtitulo">Excel (.xlsx) ou CSV com uma coluna de nome ("Nome", "Colaborador", "Funcionário"…). A comparação é feita pelo nome.</p>
      <div class="envio">
        <label class="arquivo"><span class="fraco">Arquivo</span><input type="file" accept=".xlsx,.xlsm,.csv" @change="escolher" /></label>
        <label><span class="fraco">Competência</span><input v-model="competencia" type="month" /></label>
        <button type="button" class="primario" :disabled="!arquivo || !competencia || analisando" @click="analisar">{{ analisando ? 'Analisando…' : 'Analisar' }}</button>
      </div>
      <div class="excluir">
        <span class="fraco">Empresas que a Contabilidade não registra (ficam fora desta análise):</span>
        <Autocompletar :model-value="''" :opcoes="disponiveis" vazio="Escolha uma empresa para ignorar" rotulo="Empresa" @update:model-value="excluirEmpresa" />
        <span v-for="c in excluir" :key="c" class="etiqueta">{{ rotuloEmpresa(c) }}
          <button type="button" class="fantasma" :aria-label="`Voltar ${rotuloEmpresa(c)} à análise`" @click="voltarEmpresa(c)">✕</button></span>
      </div>
      <details class="opcoes">
        <summary>Opções: situações consideradas no cadastro atual</summary>
        <label v-for="s in SITUACOES" :key="s"><input v-model="situacoes" type="checkbox" :value="s" :disabled="situacoes.length === 1 && situacoes.includes(s)" /> {{ s }}</label>
        <span class="fraco dica">A contagem do mês não usa esse filtro: vale o que o SOC contou.</span>
      </details>
    </section>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <ProgressoRelatorio :ativo="!!baixando || analisando"
      :texto="analisando ? 'Analisando a planilha…' : baixando === 'zip' ? 'Gerando as planilhas por empresa (buscando os CPFs no SOC)…' : 'Gerando o relatório…'" />
    <p v-if="avisoDownload" class="aviso" role="status">{{ avisoDownload }}. As planilhas dessas empresas saíram sem CPF; gere de novo para tentar outra vez.</p>

    <template v-if="resultado">
      <p v-if="resultado.janela" class="aviso">Período da competência no SOC: {{ dataBr(resultado.janela.inicio) }} a {{ dataBr(resultado.janela.fim) }} (exames e inativações são vistos nesse período).</p>
      <p v-if="excluidas.length" class="aviso">Ignoradas nesta análise: {{ excluidas.map(rotuloEmpresa).join(', ') }}.</p>
      <section class="cartao bloco">
        <div class="metodo-linha">
          <div>
            <h2>Resultado — competência {{ rotuloMes(resultado.competencia) }}</h2>
            <p class="subtitulo">{{ METODOS[metodo].texto }}</p>
          </div>
          <div v-if="resultado.contagem_disponivel" class="segmentado" role="radiogroup" aria-label="Como medir as vidas do SOC">
            <button v-for="(m, id) in METODOS" :key="id" type="button" role="radio" :aria-checked="metodo === id" :class="{ ativa: metodo === id }"
                    @click="metodo = id; limite = 50">{{ m.rotulo }}</button>
          </div>
        </div>
        <p v-if="!resultado.contagem_disponivel" class="aviso">A contagem de {{ rotuloMes(resultado.competencia) }} ainda não foi sincronizada: só o cadastro atual foi comparado.</p>

        <div class="grade-kpi kpis">
          <div class="cartao kpi"><div class="rotulo">Vidas cobradas no SOC</div><div class="valor">{{ num(totais.soc) }}</div><div class="nota">ativas + inativadas nos últimos 30 dias · {{ METODOS[metodo].rotulo.toLowerCase() }}</div></div>
          <div class="cartao kpi"><div class="rotulo">Vidas na planilha</div><div class="valor">{{ num(totais.contabilidade) }}</div><div class="nota">{{ resultado.arquivo }}</div></div>
          <div class="cartao kpi conferem"><div class="rotulo">Conferem</div><div class="valor">{{ num(totais.conferem) }}</div><div class="nota">{{ pct(totais.conferem, totais.soc) }} das vidas do SOC<template v-if="totais.inativados"> · {{ num(totais.inativados) }} já inativados</template><template v-if="totais.grafia_parecida"> · {{ num(totais.grafia_parecida) }} por grafia parecida</template></div></div>
          <div class="cartao kpi divergem"><div class="rotulo">Divergências</div><div class="valor">{{ num(divergem) }}</div>
            <div class="nota">{{ num(totais.avisar_serao_inativadas) }} serão inativadas + {{ num(totais.avisar_ja_inativas) }} já inativas + {{ num(comExame) }} com exame (faturar exame avulso: {{ num(totais.avulso_manter) }} mantidas ativas / {{ num(totais.avulso_inativar) }} a inativar)</div></div>
        </div>
        <p class="fraco nota-final">Diferença de vidas: <b>{{ sinal(totais.diferenca) }}</b>. É só o ponto de partida: quem diverge é identificado pelo nome, não pela conta.
          <template v-if="resultado.abas_ignoradas.length"> Abas sem coluna de nome (ignoradas): {{ resultado.abas_ignoradas.join(', ') }}.</template></p>
        <p class="fraco nota-final integridade" :class="{ alerta: naoClassificadas !== 0 }">
          Planilha ({{ num(totais.contabilidade) }}) = {{ num(totais.conferem) }} conferem + {{ num(semParNoSoc) }} sem par no SOC
          ({{ num(atual.inversos.length) }} não encontradas, {{ num(atual.inativos_fora.length) }} inativas no SOC, {{ num((atual.ativos_fora_contagem || []).length) }} ativas no SOC fora da contagem, {{ num(atual.fora_janela.length) }} admitidas depois do fechamento)
          <template v-if="naoClassificadas !== 0"> + <b>{{ num(naoClassificadas) }} não classificadas</b>: conferir.</template></p>
      </section>

      <div class="duas bloco">
        <section class="cartao">
          <h2>Das vidas do SOC, quantas conferem?</h2>
          <p class="subtitulo">O que fazer com cada vida que diverge.</p>
          <GraficoPizza :fatias="fatias" :total="totais.soc" />
        </section>
        <section class="cartao">
          <h2>Como ler</h2>
          <ul class="legenda">
            <li><i :style="{ background: COR.conferem }"></i><div><b>Conferem</b> — a pessoa está no SOC e na planilha da Contabilidade.</div></li>
            <li><i :style="{ background: COR.avisar }"></i><div><b>Serão inativadas</b> — está ativa no SOC, mas a instituição não a informou e não houve exame no mês. Avisar a instituição.</div></li>
            <li><i :style="{ background: COR.ja_inativas }"></i><div><b>Já inativas, ainda cobradas</b> — a instituição não a informou e ela já está inativa no SOC. Não há o que fazer.</div></li>
            <li><i :style="{ background: COR.avulso }"></i><div><b>Faturar exame avulso</b> — fora da planilha, mas com exame na competência: cobrar o exame pontualmente.</div></li>
          </ul>
          <div class="acoes">
            <button v-if="pode('vidas', 'exportar')" type="button" class="primario" :disabled="!!baixando" @click="baixar('relatorio')">{{ baixando === 'relatorio' ? 'Gerando…' : 'Baixar relatório (Excel): conferem e divergem' }}</button>
            <button v-if="pode('vidas', 'exportar')" type="button" :disabled="!!baixando || !divergem" @click="baixar('zip')">{{ baixando === 'zip' ? 'Gerando… (busca os CPFs no SOC)' : 'Baixar planilhas por empresa (ZIP, com CPF)' }}</button>
            <button type="button" @click="emailAberto = true">Gerar texto de e-mail</button>
          </div>
        </section>
      </div>

      <section class="cartao bloco">
        <h2>Por empresa</h2>
        <p class="subtitulo">Role a tabela para ver todas ({{ num(atual.por_empresa.length) }}). O cabeçalho fica fixo.</p>
        <FiltroTabela :linhas="atual.por_empresa" :colunas="COLUNAS_EMPRESA" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem alta">
            <table class="tabela-azul">
              <thead><tr><th>Empresa</th><th class="num">Vidas cobradas</th><th class="num">Conferem</th><th class="num">Divergências</th><th class="num">Exame avulso</th><th>% que confere</th></tr></thead>
              <tbody>
                <tr v-for="e in visiveis" :key="e.empresa">
                  <td>{{ e.empresa }}</td><td class="num numero">{{ num(e.vidas) }}</td><td class="num numero">{{ num(e.conferem) }}</td>
                  <td class="num numero" :class="{ vermelho: e.avisar }">{{ num(e.avisar) }}</td><td class="num numero">{{ num(e.avulso) }}</td>
                  <td class="barra-celula"><span class="barra"><span :style="{ width: (e.vidas ? (e.conferem / e.vidas) * 100 : 0) + '%' }"></span></span>{{ pct(e.conferem, e.vidas) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
      </section>

      <section class="cartao bloco">
        <h2>Detalhe nominal</h2>
        <div class="abas" role="tablist">
          <button v-for="a in abasPrincipais" :key="a.id" type="button" role="tab" :aria-selected="aba === a.id" :class="{ ativa: aba === a.id }" @click="trocar(a.id)">
            {{ a.rotulo }} <b>{{ num(a.n) }}</b><small v-if="a.nota" class="fraco"> · {{ a.nota }}</small></button>
        </div>
        <details class="auditoria" :open="naAuditoria">
          <summary>Auditoria (conferência interna)</summary>
          <div class="abas" role="tablist">
            <button v-for="a in abasAuditoria" :key="a.id" type="button" role="tab" :aria-selected="aba === a.id" :class="{ ativa: aba === a.id }" @click="trocar(a.id)">
              {{ a.rotulo }} <b>{{ num(a.n) }}</b></button>
          </div>
        </details>
        <p class="explica">{{ explicacao[aba] }}</p>

        <FiltroTabela v-if="aba !== 'entre'" v-model:estado="filtro" :linhas="listaCompleta" :colunas="COLUNAS_PESSOA"
                      @filtradas="lista = $event">
          <template v-if="aba === 'avisar' || aba === 'ja_inativas' || aba === 'avulso'">
            <div v-if="lista.length" class="tabela-rolagem alta">
              <table>
                <thead><tr><th>Associação</th><th>Unidade</th><th>Colaborador</th><th>Admissão</th><th>Cadastro no SOC</th>
                  <th v-if="aba === 'avulso'">Exame na competência</th><th v-else>Último exame</th><th>Situação</th><th v-if="aba === 'avulso'">Ação</th><th>Observação</th></tr></thead>
                <tbody>
                  <tr v-for="(d, i) in lista.slice(0, limite)" :key="i">
                    <td>{{ d.empresa }}</td><td>{{ d.unidade }}</td><td><b>{{ d.nome }}</b></td><td>{{ dataBr(d.admissao) }}</td><td>{{ d.situacao }}</td>
                    <td v-if="aba === 'avulso'">{{ dataBr(d.exame_competencia) }} · {{ d.tipo_exame_competencia }}</td>
                    <td v-else>{{ d.ultimo_exame ? dataBr(d.ultimo_exame) + ' · ' + d.tipo_ultimo_exame : '-' }}</td>
                    <td>{{ aba === 'avulso' ? 'Realizou exame na competência, mas não está na Contabilidade' : aba === 'ja_inativas' ? 'Já inativa no SOC, ainda cobrada' : 'Não está na Contabilidade e não realizou exame na competência' }}</td>
                    <td v-if="aba === 'avulso'">{{ d.grupo === 'a' ? 'Manter ativa' : 'Cobrar exame e inativar' }}<span v-if="d.tipo_desconhecido" class="vermelho"> ⚠</span></td>
                    <td class="fraco">{{ d.observacao }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-else-if="!listaCompleta.length" class="fraco">Nenhum registro.</p>
          </template>

          <template v-else-if="aba === 'grafia_parecida'">
            <div v-if="lista.length" class="tabela-rolagem alta">
              <table>
                <thead><tr><th>Empresa</th><th>Unidade</th><th>Nome no SOC</th><th>Nome na Contabilidade</th><th class="num">Semelhança</th></tr></thead>
                <tbody><tr v-for="(g, i) in lista.slice(0, limite)" :key="i"><td>{{ g.empresa }}</td><td>{{ g.unidade }}</td><td><b>{{ g.nome_soc }}</b></td>
                  <td><b>{{ g.nome_contabilidade }}</b></td><td class="num">{{ Math.round(g.semelhanca * 100) }}%</td></tr></tbody>
              </table>
            </div>
            <p v-else-if="!listaCompleta.length" class="fraco">Nenhum registro.</p>
          </template>

          <template v-else-if="aba === 'inativados'">
            <div v-if="lista.length" class="tabela-rolagem alta">
              <table>
                <thead><tr><th>Associação</th><th>Unidade</th><th>Colaborador</th><th>Admissão</th><th>Data da inativação</th><th>Observação</th></tr></thead>
                <tbody>
                  <tr v-for="(d, i) in lista.slice(0, limite)" :key="i">
                    <td>{{ d.empresa }}</td><td>{{ d.unidade }}</td><td><b>{{ d.nome }}</b></td><td>{{ dataBr(d.admissao) }}</td>
                    <td>{{ d.inativacao ? dataBr(d.inativacao) : '-' }}</td><td class="fraco">{{ d.observacao }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-else-if="!listaCompleta.length" class="fraco">Nenhum registro.</p>
          </template>

          <template v-else-if="aba === 'inversos' || aba === 'inativos_fora' || aba === 'fora_janela' || aba === 'ativos_fora_contagem'">
            <div v-if="lista.length" class="tabela-rolagem alta">
              <table>
                <thead><tr><th>Empresa na planilha</th><th>Nome na planilha</th><th>Aba</th><th>Observação</th></tr></thead>
                <tbody><tr v-for="(p, i) in lista.slice(0, limite)" :key="i"><td>{{ p.empresa || '-' }}</td><td><b>{{ p.nome }}</b></td><td>{{ p.aba }}</td><td class="fraco">{{ p.observacao }}</td></tr></tbody>
              </table>
            </div>
            <p v-else-if="!listaCompleta.length" class="fraco">Nenhum registro.</p>
          </template>

        </FiltroTabela>

        <template v-if="aba === 'entre' && entre">
          <h3>Só no cadastro atual ({{ num(entre.so_cadastro.length) }})</h3>
          <FiltroTabela :linhas="entre.so_cadastro" :colunas="COLUNAS_PESSOA" v-slot="{ linhas: visiveis }">
            <div class="tabela-rolagem alta">
              <table>
                <thead><tr><th>Associação</th><th>Unidade</th><th>Colaborador</th><th>Admissão</th><th>Observação</th></tr></thead>
                <tbody><tr v-for="(d, i) in visiveis.slice(0, limite)" :key="i"><td>{{ d.empresa }}</td><td>{{ d.unidade }}</td><td><b>{{ d.nome }}</b></td>
                  <td>{{ dataBr(d.admissao) }}</td><td class="fraco">{{ d.observacao }}</td></tr></tbody>
              </table>
            </div>
          </FiltroTabela>
          <h3>Só na contagem ({{ num(entre.so_contagem.length) }})</h3>
          <FiltroTabela :linhas="entre.so_contagem" :colunas="COLUNAS_PESSOA" v-slot="{ linhas: visiveis }">
            <div class="tabela-rolagem alta">
              <table>
                <thead><tr><th>Associação</th><th>Unidade</th><th>Colaborador</th><th>Situação na contagem</th><th>Observação</th></tr></thead>
                <tbody><tr v-for="(d, i) in visiveis.slice(0, limite)" :key="i"><td>{{ d.empresa }}</td><td>{{ d.unidade }}</td><td><b>{{ d.nome }}</b></td>
                  <td>{{ d.situacao }}</td><td class="fraco">{{ d.observacao }}</td></tr></tbody>
              </table>
            </div>
          </FiltroTabela>
        </template>

        <button v-if="totalAba > limite" type="button" class="secundario mais" @click="limite += 50">Mostrar mais</button>
      </section>

      <EmailsConciliacao v-if="emailAberto" :resultado="atual" :competencia="resultado.competencia" :janela="resultado.janela"
        :arquivo="arquivo" :metodo="metodo" :situacoes="situacoes" :excluidas="excluidas" @fechar="emailAberto = false" />
    </template>
    </template>
  </main>
</template>

<style scoped>
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 14px; }
.passos { display: flex; gap: 10px; flex-wrap: wrap; list-style: none; padding: 0; margin: 0 0 14px; }
.passos li { display: flex; align-items: center; gap: 8px; background: var(--superficie-2); border-radius: 99px; padding: 6px 14px 6px 6px; font-size: 13px; color: var(--texto-2); }
.passos b { display: inline-grid; place-items: center; width: 22px; height: 22px; border-radius: 50%; background: var(--marca); color: #fff; font-size: 12px; }
.envio { display: flex; gap: 14px; align-items: flex-end; flex-wrap: wrap; }
.envio label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.auditoria { margin: 8px 0 4px; font-size: 13px; }
.auditoria summary { cursor: pointer; color: var(--texto-2); font-weight: 600; }
.integridade.alerta { color: var(--texto-b42318); }
.excluir { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 12px; font-size: 13px; }
.etiqueta { display: inline-flex; align-items: center; gap: 4px; background: var(--superficie-2); border-radius: 999px; padding: 3px 4px 3px 10px; }
.opcoes { margin-top: 12px; font-size: 13px; }
.opcoes summary { cursor: pointer; color: var(--destaque); font-weight: 600; }
.opcoes label { display: inline-flex; flex-direction: row; align-items: center; gap: 5px; margin: 8px 14px 0 0; cursor: pointer; }
.dica { font-size: 12px; display: block; margin-top: 6px; }
.bloco { margin-top: 16px; }
.modo { margin-bottom: 14px; }
.metodo-linha { display: flex; justify-content: space-between; align-items: flex-start; gap: 14px; flex-wrap: wrap; margin-bottom: 14px; }
.segmentado { display: inline-flex; border: 1px solid var(--grade); border-radius: 10px; overflow: hidden; }
.segmentado button { border: 0; border-radius: 0; background: var(--superficie); padding: 8px 14px; cursor: pointer; color: var(--texto-2); }
.segmentado button.ativa { background: var(--marca); color: #fff; font-weight: 600; }
.aviso { background: var(--superficie-2); border-radius: 10px; padding: 9px 12px; font-size: 13px; margin: 0 0 12px; }
.kpis { margin-top: 4px; }
.kpi.conferem { border-left: 4px solid #0ca30c; }
.kpi.divergem { border-left: 4px solid #d03b3b; }
.nota-final { font-size: 12.8px; margin: 12px 0 0; }
.duas { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; }
@media (max-width: 1000px) { .duas { grid-template-columns: 1fr; } }
.legenda { list-style: none; padding: 0; margin: 12px 0 16px; display: grid; gap: 12px; font-size: 13.5px; color: var(--texto-2); }
.legenda li { display: flex; gap: 10px; align-items: flex-start; }
.legenda i { flex: none; width: 14px; height: 14px; border-radius: 4px; margin-top: 3px; }
.legenda b { color: var(--texto); }
.acoes { display: flex; gap: 10px; flex-wrap: wrap; }
.num { text-align: right; }
td.vermelho { color: var(--texto-d03b3b); font-weight: 700; }
.barra-celula { white-space: nowrap; font-size: 12.5px; }
.barra { display: inline-block; width: 90px; height: 8px; background: var(--grade); border-radius: 99px; margin-right: 8px; overflow: hidden; vertical-align: middle; }
.barra span { display: block; height: 100%; background: #0ca30c; }
.abas { display: flex; gap: 6px; flex-wrap: wrap; margin: 12px 0 8px; border-bottom: 1px solid var(--grade); }
.abas button { background: none; border: 0; border-bottom: 3px solid transparent; border-radius: 0; padding: 8px 12px; cursor: pointer; color: var(--texto-2); }
.abas button.ativa { border-bottom-color: var(--destaque); color: var(--destaque); font-weight: 700; }
.explica { background: var(--superficie-2); border-radius: 10px; padding: 9px 12px; font-size: 12.8px; color: var(--texto-2); margin: 0 0 12px; }
h3 { font-size: 14px; margin: 14px 0 6px; }
.mais { margin-top: 10px; }
</style>
