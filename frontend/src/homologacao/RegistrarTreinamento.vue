<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import Autocompletar from '../components/Autocompletar.vue'
import { dataBr, hojeIso } from '../periodo.js'
import { pode, telaLiberada } from '../sessao.js'
import Campo from './componentes/Campo.vue'
import Chips from './componentes/Chips.vue'
import ColarArquivo from './componentes/ColarArquivo.vue'
import FaixaAviso from './componentes/FaixaAviso.vue'
import ListaMarcar from './componentes/ListaMarcar.vue'
import Icone from './componentes/Icone.vue'
import Molde from './componentes/Molde.vue'
import SeletorCartoes from './componentes/SeletorCartoes.vue'
import { carregarOpcoes, empresaPorCodigo, mensagemDe, nomeBusca, opcoes, useUnidades } from './dados.js'
import PrevisaoTreinamento from './PrevisaoTreinamento.vue'
import NaoSeAplica from './NaoSeAplica.vue'
import TreinamentoClinica from './TreinamentoClinica.vue'

const MODOS = [
  { valor: 'realizado', rotulo: 'Já foi realizado' },
  { valor: 'previsao', rotulo: 'Previsão' },
  { valor: 'nao_se_aplica', rotulo: 'Não se aplica' },
  { valor: 'clinica', rotulo: 'Clínica credenciada' },
]
const modo = ref('realizado')
// Quem veio de Consultar treinamentos volta para a mesma aba
const route = useRoute()
const router = useRouter()
const volta = computed(() => route.query.volta)
const destino = computed(() => ({ path: '/treinamentos/consultar', query: volta.value ? { aba: volta.value } : {} }))

const TIPOS = [
  { valor: 'novo', rotulo: 'Novo treinamento', descricao: 'Primeira vez com este conteúdo' },
  { valor: 'revisao', rotulo: 'Revisão de treinamento', descricao: 'Reforço de um treinamento já feito' },
]
// Cada unidade escolhida leva a sua lista: { codigo, participantes }
const vazio = () => ({ empresa: '', unidades: [], treinamento: '', instrutor: opcoes.nome, data: '', horario: '', tipo: 'novo' })
const form = reactive(vazio())
const erros = reactive({ participantes: {} })
const confirmacao = ref('')
const falha = ref('')
const salvando = ref(false)
// Comprovante (opcional): colado ou escolhido; vai depois do registro salvo, ligado a todos os registros criados
const arquivo = ref(null)
const unidades = useUnidades(() => form.empresa)

// Treinamentos que valem para o tipo da empresa escolhida
const treinamentos = computed(() => {
  const tipo = empresaPorCodigo(form.empresa)?.tipo
  return opcoes.treinamentos.filter((t) => !tipo || t[tipo] !== 'nao')
    .map((t) => ({ ...t, rotulo: tipo && t[tipo] === 'opcional' ? `${t.nome} (opcional)` : t.nome }))
})
watch(treinamentos, (lista) => { if (form.treinamento && !lista.some((t) => t.id === form.treinamento)) form.treinamento = '' })

// O erro de um campo some assim que ele é preenchido
for (const campo of ['empresa', 'treinamento', 'instrutor', 'data']) {
  watch(() => form[campo], (valor) => { if (valor) erros[campo] = '' })
}

// Unidades: cada escolha vira um bloco em "Quem foi treinado", com os participantes dela
const nomeDaUnidade = (codigo) => unidades.value.find((u) => u.codigo === codigo)?.nome ?? codigo
const marcadas = computed(() => form.unidades.map((u) => u.codigo))
const temNomes = computed(() => form.unidades.some((u) => u.participantes.length))
const textoUnidade = computed(() => {
  if (!form.empresa) return 'Escolha a instituição primeiro'
  const n = form.unidades.length
  return n ? `${n} ${n === 1 ? 'marcada' : 'marcadas'} · digite para buscar` : 'Marque uma ou mais unidades'
})

function escolherEmpresa(codigo) {
  if (temNomes.value && !window.confirm('Trocar a instituição apaga os nomes já informados. Continuar?')) {
    document.activeElement?.blur() // o campo volta a mostrar a instituição que continua escolhida
    return
  }
  if (codigo !== form.empresa) largarAgenda()
  form.empresa = codigo
  form.unidades = []
  erros.participantes = {}
  fecharNome()
}
function marcarUnidades(codigos) {
  const saem = form.unidades.filter((u) => !codigos.includes(u.codigo))
  const comNomes = saem.filter((u) => u.participantes.length)
  if (comNomes.length) {
    const quais = comNomes.length === 1 ? `"${nomeDaUnidade(comNomes[0].codigo)}" apaga os nomes dela` : `${comNomes.length} unidades apaga os nomes delas`
    if (!window.confirm(`Tirar ${quais}. Continuar?`)) return
  }
  if (saem.some((u) => u.codigo === adicionando.value)) fecharNome()
  for (const u of saem) delete erros.participantes[u.codigo]
  const novas = codigos.filter((c) => !marcadas.value.includes(c)).map((codigo) => ({ codigo, participantes: [] }))
  form.unidades = [...form.unidades.filter((u) => codigos.includes(u.codigo)), ...novas]
  if (form.unidades.length) erros.unidades = ''
}
const removerUnidade = (codigo) => marcarUnidades(marcadas.value.filter((c) => c !== codigo))

// Participantes: campo de texto que aparece no lugar do botão, numa unidade de cada vez
const adicionando = ref('')
const nome = ref('')
const erroNome = ref('')
let campoNome = null

function fecharNome() {
  adicionando.value = ''
  nome.value = ''
  erroNome.value = ''
}
async function abrirNome(codigo) {
  adicionar() // o que foi digitado em outra unidade não se perde
  fecharNome()
  adicionando.value = codigo
  await nextTick()
  campoNome?.focus()
}
function adicionar() {
  const unidade = form.unidades.find((u) => u.codigo === adicionando.value)
  const novo = nome.value.trim().replace(/\s+/g, ' ')
  if (!unidade || !novo) return
  if (unidade.participantes.some((p) => nomeBusca(p) === nomeBusca(novo))) {
    erroNome.value = `"${novo}" já está na lista.`
    return
  }
  unidade.participantes.push(novo)
  nome.value = ''
  erroNome.value = ''
  delete erros.participantes[unidade.codigo]
}
async function cancelarNome() {
  const codigo = adicionando.value
  fecharNome()
  await nextTick()
  document.getElementById(`adicionar-${codigo}`)?.focus()
}

// Vindo da agenda ("Registrar como realizado"): o formulário chega preenchido com a chamada
const daAgenda = ref([]) // as previsões da chamada
const doTreino = ref([]) // quando a chamada tem mais de um treinamento: quais foram feitos
const opcoesDaChamada = computed(() => [...new Map(daAgenda.value.map((p) => [p.treinamento_id, p.treinamento]))]
  .map(([valor, rotulo]) => ({ valor, rotulo })))
const varios = computed(() => opcoesDaChamada.value.length > 1)
watch(doTreino, (v) => { if (v.length) erros.treinamento = '' })
// Cada unidade leva os treinamentos marcados que estavam previstos para ela (unidade acrescentada à mão leva todos)
function treinosDa(codigo) {
  const previstos = daAgenda.value.filter((p) => p.unidade_codigo === codigo).map((p) => p.treinamento_id)
  return doTreino.value.filter((t) => !previstos.length || previstos.includes(t))
}
function largarAgenda() {
  daAgenda.value = []
  doTreino.value = []
}
async function preencherDaAgenda() {
  const ids = String(route.query.previsoes || '').split(',').map(Number)
  const empresa = String(route.query.empresa || '')
  if (!route.query.previsoes || !empresa) return
  try {
    const itens = (await api.homPrevisoes({ empresa })).previsoes.filter((p) => ids.includes(p.id))
    if (!itens.length) {
      falha.value = 'Essa chamada não está mais em aberto. Confira na Agenda.'
      return
    }
    const [primeira] = itens
    Object.assign(form, { empresa, instrutor: primeira.instrutor, data: primeira.data, horario: primeira.horario,
      unidades: [...new Set(itens.map((p) => p.unidade_codigo))].map((codigo) => ({ codigo, participantes: [] })) })
    daAgenda.value = itens
    if (varios.value) doTreino.value = opcoesDaChamada.value.map((o) => o.valor)
    else form.treinamento = primeira.treinamento_id
  } catch (e) {
    falha.value = mensagemDe(e)
  }
}

// Últimos registrados e quem já fez o treinamento escolhido em cada unidade (para o aviso da revisão)
const ultimos = ref([])
const anteriores = ref({})
const codigosMarcados = computed(() => marcadas.value.join(','))
async function consultar() {
  const { empresa, treinamento } = form
  const codigos = codigosMarcados.value
  try {
    const dados = await api.homRegistrar({ empresa, unidades: codigos, treinamento })
    if (empresa !== form.empresa || codigos !== codigosMarcados.value || treinamento !== form.treinamento) return
    ultimos.value = dados.ultimos
    anteriores.value = dados.por_unidade ?? {}
  } catch (e) {
    falha.value = mensagemDe(e)
  }
}
watch([codigosMarcados, () => form.treinamento], consultar, { immediate: true })

// Registro antigo (da planilha) não tem os nomes: nesse caso não dá para afirmar nada
const semAnterior = computed(() => (form.tipo !== 'revisao' || !form.treinamento ? [] : form.unidades.flatMap((u) => {
  const info = anteriores.value[u.codigo]
  if (!info || info.sem_nomes) return []
  const pessoas = u.participantes.filter((p) => !info.ja_treinados.includes(nomeBusca(p)))
  return u.participantes.length && !pessoas.length ? [] : [{ unidade: nomeDaUnidade(u.codigo), pessoas }]
})))

carregarOpcoes().then(() => {
  if (!form.instrutor) form.instrutor = opcoes.nome
  return preencherDaAgenda()
})

function erroDosTreinos() {
  if (!doTreino.value.length) return 'Marque pelo menos um treinamento.'
  const sem = form.unidades.find((u) => !treinosDa(u.codigo).length)
  return sem ? `Marque um treinamento de ${nomeDaUnidade(sem.codigo)} ou tire essa unidade.` : ''
}
function validar() {
  const falta = (valor, texto) => (valor ? '' : texto)
  Object.assign(erros, {
    empresa: falta(form.empresa, 'Escolha a instituição.'),
    unidades: falta(form.unidades.length, 'Escolha a unidade.'),
    treinamento: varios.value ? erroDosTreinos() : falta(form.treinamento, 'Escolha o treinamento.'),
    instrutor: falta(form.instrutor, 'Escolha quem realizou.'),
    data: !form.data ? 'Informe a data.' : form.data > hojeIso() ? 'A data não pode ser futura.' : '',
    participantes: Object.fromEntries(form.unidades.filter((u) => !u.participantes.length)
      .map((u) => [u.codigo, 'Adicione pelo menos um participante.'])),
  })
  const { participantes, ...campos } = erros
  return Object.values(campos).every((e) => !e) && !Object.keys(participantes).length
}

async function salvar() {
  confirmacao.value = ''
  falha.value = ''
  adicionar() // nome digitado e ainda sem Enter entra na lista
  if (!validar()) {
    await nextTick()
    document.querySelector('.proto [aria-invalid="true"]')?.focus()
    return
  }
  salvando.value = true
  try {
    const { unidades: escolhidas, ...campos } = form
    const resposta = await api.homSalvarTreinamento({
      ...campos, unidades: escolhidas.map((u) => ({ unidade: u.codigo, participantes: u.participantes,
        ...(varios.value ? { treinamentos: treinosDa(u.codigo) } : {}) })),
    })
    const feito = varios.value
      ? opcoesDaChamada.value.filter((o) => doTreino.value.includes(o.valor)).map((o) => o.rotulo).join(', ')
      : treinamentos.value.find((t) => t.id === form.treinamento)?.nome
    const nomes = form.unidades.map((u) => nomeDaUnidade(u.codigo))
    const onde = nomes.length > 1 ? `${nomes.length} unidades: ${nomes.join(', ')}` : nomes[0]
    confirmacao.value = `Treinamento "${feito}" salvo para ${onde}.`
    if (resposta.desfez_nao_se_aplica) confirmacao.value += ' Ele estava como "não se aplica"; essa marca foi desfeita.'
    if (arquivo.value) {
      try {
        await api.homAnexarComprovante(arquivo.value, resposta.ids)
        confirmacao.value += ' Comprovante anexado.'
      } catch (e) {
        falha.value = `O treinamento foi salvo, mas o comprovante não: ${mensagemDe(e)} Anexe em Consultar treinamentos.`
      }
    } else {
      confirmacao.value += ' Ficou sem comprovante.'
    }
    Object.assign(form, vazio())
    arquivo.value = null
    if (route.query.previsoes) router.replace({ query: volta.value ? { volta: volta.value } : {} })
    largarAgenda()
    fecharNome()
    await consultar()
  } catch (e) {
    falha.value = mensagemDe(e)
  } finally {
    salvando.value = false
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }
}
</script>

<template>
  <Molde titulo="Registrar treinamento" subtitulo="Suporte de Sistemas · todos os campos são obrigatórios, menos os marcados como opcionais.">
    <template #aviso>
      <router-link v-if="volta && telaLiberada('consulta_treinamentos')" :to="destino" class="voltar">← Voltar para Consultar treinamentos</router-link>
      <FaixaAviso v-if="confirmacao" fechavel class="confirmacao" @fechar="confirmacao = ''">
        {{ confirmacao }} <router-link v-if="telaLiberada('consulta_treinamentos')" :to="destino">Ver em Consultar</router-link>
      </FaixaAviso>
      <FaixaAviso v-if="falha || opcoes.erro" tom="alerta" class="confirmacao">{{ falha || opcoes.erro }}</FaixaAviso>
    </template>

    <PrevisaoTreinamento v-if="modo === 'previsao'">
      <SeletorCartoes v-model="modo" rotulo="O que você vai registrar?" :opcoes="MODOS" compacto />
    </PrevisaoTreinamento>

    <NaoSeAplica v-else-if="modo === 'nao_se_aplica'">
      <SeletorCartoes v-model="modo" rotulo="O que você vai registrar?" :opcoes="MODOS" compacto />
    </NaoSeAplica>

    <TreinamentoClinica v-else-if="modo === 'clinica'">
      <SeletorCartoes v-model="modo" rotulo="O que você vai registrar?" :opcoes="MODOS" compacto />
    </TreinamentoClinica>

    <div v-else class="colunas">
      <form class="h-cartao formulario" novalidate @submit.prevent="salvar">
        <section>
          <SeletorCartoes v-model="modo" rotulo="O que você vai registrar?" :opcoes="MODOS" compacto />
        </section>

        <section aria-labelledby="parte-onde">
          <h2 id="parte-onde" class="h-titulo"><span class="h-icone"><Icone nome="predio" /></span>Onde e o que foi feito</h2>
          <div class="grade">
            <Campo rotulo="Instituição/Associação" :erro="erros.empresa">
              <Autocompletar :model-value="form.empresa" :opcoes="opcoes.empresas" vazio="Selecione a instituição" rotulo="Instituição/Associação" limpavel
                             @update:model-value="escolherEmpresa" />
            </Campo>
            <Campo rotulo="Unidades" :erro="erros.unidades">
              <Autocompletar model-value="" :opcoes="unidades" :marcados="marcadas" :vazio="textoUnidade" :desabilitado="!form.empresa" rotulo="Unidades"
                             sem-vazio @update:marcados="marcarUnidades" />
            </Campo>
            <ListaMarcar v-if="varios" v-model="doTreino" titulo="Treinamentos da chamada" :itens="opcoesDaChamada" :erro="erros.treinamento" />
            <Campo v-else rotulo="Treinamento realizado" :erro="erros.treinamento">
              <Autocompletar :model-value="String(form.treinamento ?? '')" :opcoes="treinamentos.map((t) => ({ valor: String(t.id), rotulo: t.rotulo }))"
                             vazio="Selecione o treinamento" rotulo="Treinamento realizado" limpavel
                             @update:model-value="(v) => { form.treinamento = treinamentos.find((t) => String(t.id) === v)?.id ?? '' }" />
            </Campo>
            <Campo rotulo="Quem realizou" :erro="erros.instrutor">
              <Autocompletar v-model="form.instrutor" :opcoes="opcoes.instrutores" vazio="Selecione a pessoa" rotulo="Quem realizou" limpavel />
            </Campo>
            <Campo v-slot="{ atributos }" rotulo="Data da realização" :erro="erros.data">
              <input v-bind="atributos" v-model="form.data" type="date" :max="hojeIso()" />
            </Campo>
            <Campo v-slot="{ atributos }" rotulo="Horário (opcional)">
              <input v-bind="atributos" v-model="form.horario" type="time" />
            </Campo>
          </div>
        </section>

        <section aria-labelledby="parte-quem">
          <h2 id="parte-quem" class="h-titulo"><span class="h-icone"><Icone nome="grupo" /></span>Quem foi treinado</h2>
          <p v-if="!form.unidades.length" class="fraco">Escolha a unidade para informar os participantes.</p>
          <div v-for="u in form.unidades" :key="u.codigo" class="da-unidade">
            <div class="cabeca">
              <h3>{{ nomeDaUnidade(u.codigo) }}</h3>
              <span v-if="u.participantes.length" class="contador">{{ u.participantes.length }}</span>
              <button type="button" class="tirar" :aria-label="`Tirar a unidade ${nomeDaUnidade(u.codigo)}`" @click="removerUnidade(u.codigo)">Tirar unidade</button>
            </div>
            <div class="participantes">
              <Chips :itens="u.participantes" @remover="(n) => u.participantes.splice(n, 1)" />
              <div v-if="adicionando === u.codigo" class="novo-nome">
                <input :ref="(el) => { campoNome = el }" v-model="nome" type="text" :aria-label="`Nome do participante de ${nomeDaUnidade(u.codigo)}`"
                       placeholder="Nome do participante" :aria-invalid="erroNome ? 'true' : undefined"
                       @keydown.enter.prevent="adicionar" @keydown.esc.prevent="cancelarNome" />
                <span class="fraco">Enter adiciona, Esc cancela</span>
              </div>
              <button v-else :id="`adicionar-${u.codigo}`" type="button" class="h-botao pequeno adicionar"
                      :aria-invalid="erros.participantes[u.codigo] ? 'true' : undefined" @click="abrirNome(u.codigo)">
                <Icone nome="mais" :tamanho="14" />Adicionar participante
              </button>
              <p v-if="erroNome && adicionando === u.codigo" class="h-erro-campo" role="alert">{{ erroNome }}</p>
              <p v-if="erros.participantes[u.codigo]" class="h-erro-campo">{{ erros.participantes[u.codigo] }}</p>
            </div>
          </div>
        </section>

        <section>
          <SeletorCartoes v-model="form.tipo" rotulo="Tipo" :opcoes="TIPOS.map(({ valor, rotulo }) => ({ valor, rotulo }))" compacto />
          <FaixaAviso v-if="semAnterior.length" tom="alerta" class="alerta-revisao">
            Não foi encontrado treinamento anterior para essa combinação de pessoa e treinamento<template v-for="s in semAnterior" :key="s.unidade"><br v-if="form.unidades.length > 1" /><template v-if="form.unidades.length > 1"> {{ s.unidade }}</template><template v-if="s.pessoas.length">: {{ s.pessoas.join(', ') }}</template></template>.
          </FaixaAviso>
        </section>

        <section>
          <div class="comprovante">
            <span>Comprovante (print da chamada ou PDF, opcional)</span>
            <ColarArquivo v-model="arquivo" na-pagina />
          </div>
        </section>

        <div class="acoes">
          <button v-if="pode('registro_treinamento', 'inclusao')" type="submit" class="h-botao primario" :disabled="salvando">
            <Icone nome="ok" :tamanho="16" />{{ salvando ? 'Salvando…' : form.unidades.length > 1 ? `Salvar nas ${form.unidades.length} unidades` : 'Salvar treinamento' }}
          </button>
          <p v-else class="fraco">Seu acesso a esta tela permite apenas consultar.</p>
        </div>
      </form>

      <aside class="h-cartao ultimos" aria-labelledby="titulo-ultimos">
        <h2 id="titulo-ultimos" class="h-titulo"><span class="h-icone"><Icone nome="relogio" /></span>Últimos registrados</h2>
        <p v-if="!ultimos.length" class="fraco">Nenhum treinamento registrado ainda.</p>
        <ul v-else>
          <li v-for="t in ultimos" :key="t.id">
            <b>{{ t.treinamento }}</b>
            <span>{{ t.unidade }}</span>
            <small class="fraco">{{ dataBr(t.data) }} · {{ t.participantes.length }} participante(s) · {{ t.registrado_por }}</small>
          </li>
        </ul>
        <router-link v-if="telaLiberada('consulta_treinamentos')" to="/treinamentos/consultar">Ver todos</router-link>
      </aside>
    </div>
  </Molde>
</template>

<style scoped>
.voltar { display: inline-block; margin-bottom: 12px; font-size: 13px; }
.confirmacao { margin-bottom: 18px; }
.confirmacao a { margin-left: 8px; text-decoration: underline; color: inherit; font-weight: 700; }
.colunas { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 18px; align-items: start; }
@media (max-width: 1180px) { .colunas { grid-template-columns: minmax(0, 1fr); } }
.formulario { display: flex; flex-direction: column; padding-top: 6px; padding-bottom: 18px; }
.formulario section { padding: 10px 0 12px; border-bottom: 1px solid var(--borda); }
.formulario h2 { margin-bottom: 10px; }
.grade { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px 16px; }
.grade > * { grid-column: span 2; }
.grade > fieldset { grid-column: 1 / -1; }
.grade > :nth-child(-n+2) { grid-column: span 3; }
@media (max-width: 640px) { .grade > * { grid-column: 1 / -1; } .grade > :nth-child(-n+2) { grid-column: 1 / -1; } }
.contador { font-size: 12px; font-weight: 700; min-width: 22px; text-align: center; padding: 1px 7px; border-radius: 99px; background: var(--marca); color: #fff; }
.da-unidade { padding: 10px 0; border-top: 1px solid var(--borda); }
.da-unidade:first-of-type { border-top: 0; padding-top: 0; }
.cabeca { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.cabeca h3 { margin: 0; font-size: 13px; font-weight: 700; }
.tirar { margin-left: auto; background: none; border: 0; padding: 2px 4px; color: var(--destaque); font-weight: 700; font-size: 12px; cursor: pointer; }
.participantes { display: flex; flex-direction: column; align-items: flex-start; gap: 10px; }
.adicionar { border-style: dashed; color: var(--destaque); }
.novo-nome { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; font-size: 12px; }
.novo-nome input { width: 280px; max-width: 100%; }
.alerta-revisao { margin-top: 12px; }
.comprovante { display: flex; flex-direction: column; gap: 6px; font-size: 13px; font-weight: 600; }
.acoes { display: flex; justify-content: flex-end; padding-top: 12px; }
.ultimos ul { list-style: none; margin: 14px 0; padding: 0; }
.ultimos li { display: flex; flex-direction: column; gap: 2px; padding: 11px 0; border-top: 1px solid var(--borda); font-size: 13px; }
.ultimos a { font-weight: 700; font-size: 13px; }
</style>
