<script setup>
// Agenda por mês, em lista ou em quadro. Os atrasados aparecem em qualquer mês, e a busca procura em todos os meses.
import { computed, ref, watch } from 'vue'
import { api } from '../api.js'
import { hojeIso } from '../periodo.js'
import Chamada from './componentes/Chamada.vue'
import FaixaAviso from './componentes/FaixaAviso.vue'
import { carregarOpcoes, mensagemDe, nomeBusca } from './dados.js'

const FILTROS = [
  { valor: '', rotulo: 'Todos' }, { valor: 'previsto', rotulo: 'Previsto' }, { valor: 'agendado', rotulo: 'Agendado' },
  { valor: 'atrasado', rotulo: 'Atrasado' }, { valor: 'realizado', rotulo: 'Realizado' },
]
const COLUNAS = [{ valor: 'previsto', rotulo: 'Previstos' }, { valor: 'agendado', rotulo: 'Agendados' }, { valor: 'realizado', rotulo: 'Realizados' }]
const MESES = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro']
const PAGINA = 30

const lembrada = () => { try { return localStorage.getItem('agenda-visao') } catch { return null } }
const visao = ref(lembrada() === 'quadro' ? 'quadro' : 'lista')
watch(visao, (v) => { try { localStorage.setItem('agenda-visao', v) } catch { /* sem guardar */ } })

const mes = ref(hojeIso().slice(0, 7))
const filtro = ref('')
const busca = ref('')
const dados = ref(null)
const falha = ref('')

async function carregar() {
  const pedido = mes.value
  try {
    const resposta = await api.homAgenda(pedido)
    if (pedido === mes.value) {
      dados.value = resposta
      falha.value = ''
    }
  } catch (e) {
    falha.value = mensagemDe(e)
  }
}
carregarOpcoes()
carregar()

const nomeDoMes = computed(() => `${MESES[Number(mes.value.slice(5)) - 1]} de ${mes.value.slice(0, 4)}`)
function mudarMes(passo) {
  const [ano, numero] = mes.value.split('-').map(Number)
  const data = new Date(ano, numero - 1 + passo, 1)
  irPara(`${data.getFullYear()}-${String(data.getMonth() + 1).padStart(2, '0')}`)
}
function irPara(novo) {
  mes.value = novo
  dados.value = null
  carregar()
}

const procurando = computed(() => nomeBusca(busca.value))
const achou = (l) => nomeBusca([l.empresa, ...l.unidades, ...l.treinamentos, l.instrutor].join(' ')).includes(procurando.value)
// O que a tela mostra antes do filtro de situação: os atrasados e, do resto, o mês escolhido (ou o que a busca achar)
const atrasadas = computed(() => (dados.value?.marcados ?? []).filter((l) => l.atrasado && (!procurando.value || achou(l))))
const emDia = computed(() => {
  const marcadas = (dados.value?.marcados ?? []).filter((l) => !l.atrasado && (procurando.value ? achou(l) : l.data.startsWith(mes.value)))
  const feitas = (dados.value?.realizados ?? []).filter((l) => !procurando.value || achou(l))
  return [...marcadas, ...feitas].sort((a, b) => `${a.data}${a.horario}`.localeCompare(`${b.data}${b.horario}`))
})
const todas = computed(() => [...atrasadas.value, ...emDia.value])
const noFiltro = (l, f) => !f || (f === 'atrasado' ? l.atrasado : l.situacao === f)
const quantos = (f) => todas.value.filter((l) => noFiltro(l, f)).length

const blocos = computed(() => {
  if (visao.value === 'quadro') {
    return COLUNAS.map((c) => ({ id: c.valor, titulo: c.rotulo, linhas: todas.value.filter((l) => l.situacao === c.valor) }))
  }
  const atrasados = atrasadas.value.filter((l) => noFiltro(l, filtro.value))
  const resto = emDia.value.filter((l) => noFiltro(l, filtro.value))
  return [
    ...(atrasados.length ? [{ id: 'atrasados', titulo: 'Atrasados', linhas: atrasados }] : []),
    ...(filtro.value !== 'atrasado' ? [{ id: 'resto', titulo: procurando.value ? 'Resultado da busca' : nomeDoMes.value, linhas: resto }] : []),
  ]
})

// Com muitas previsões, mostra aos poucos
const mostrar = ref({})
watch([visao, filtro, busca, mes], () => { mostrar.value = {} })
const limite = (b) => mostrar.value[b.id] ?? PAGINA
const chave = (l) => `${l.situacao}|${l.data}|${l.horario}|${l.empresa_codigo}|${l.instrutor}`
</script>

<template>
  <FaixaAviso v-if="falha" tom="alerta" class="aviso">{{ falha }}</FaixaAviso>

  <div class="barra">
    <div class="meses">
      <button type="button" class="h-botao pequeno" aria-label="Mês anterior" @click="mudarMes(-1)">‹</button>
      <b aria-live="polite">{{ nomeDoMes }}</b>
      <button type="button" class="h-botao pequeno" aria-label="Próximo mês" @click="mudarMes(1)">›</button>
      <button v-if="mes !== hojeIso().slice(0, 7)" type="button" class="h-botao pequeno" @click="irPara(hojeIso().slice(0, 7))">Este mês</button>
    </div>
    <input v-model="busca" type="search" class="busca" placeholder="Buscar unidade, treinamento ou pessoa" aria-label="Buscar na agenda" />
    <div class="formas" role="group" aria-label="Forma de ver">
      <button type="button" :aria-pressed="visao === 'lista'" @click="visao = 'lista'">Lista</button>
      <button type="button" :aria-pressed="visao === 'quadro'" @click="visao = 'quadro'">Kanban</button>
    </div>
  </div>

  <div v-if="visao === 'lista'" class="situacoes" role="group" aria-label="Situação">
    <button v-for="f in FILTROS" :key="f.valor" type="button" :class="f.valor" :aria-pressed="filtro === f.valor" @click="filtro = f.valor">
      {{ f.rotulo }} <span class="numero">{{ quantos(f.valor) }}</span>
    </button>
  </div>

  <p v-if="!dados" class="h-cartao vazio">Carregando…</p>
  <div v-else :class="visao === 'quadro' ? 'quadro' : 'lista'">
    <section v-for="b in blocos" :key="b.id" class="h-cartao bloco" :class="b.id">
      <h2 class="h-titulo">{{ b.titulo }} <span class="fraco quantos">{{ b.linhas.length }}</span></h2>
      <p v-if="!b.linhas.length" class="vazio">{{ procurando ? 'Nada encontrado.' : 'Nada neste mês.' }}</p>
      <div v-else class="itens">
        <Chamada v-for="l in b.linhas.slice(0, limite(b))" :key="chave(l)" :linha="l" :cartao="visao === 'quadro'" @mudou="carregar" />
        <button v-if="b.linhas.length > limite(b)" type="button" class="h-botao mais" @click="mostrar[b.id] = limite(b) + PAGINA">Mostrar mais</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.aviso { margin-bottom: 14px; }
.barra { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin: 4px 0 14px; }
.meses { display: flex; align-items: center; gap: 8px; }
.meses b { min-width: 170px; text-align: center; }
.proto .busca { flex: 1; width: auto; min-width: 220px; max-width: 420px; height: 38px; margin-left: auto; }
.formas { display: inline-flex; gap: 4px; padding: 3px; border: 1px solid var(--borda); border-radius: 10px; }
.formas button { background: none; border: 0; border-radius: 8px; padding: 5px 14px; font: inherit; font-weight: 700; color: var(--texto-2); cursor: pointer; }
.formas button[aria-pressed='true'] { background: var(--marca); color: #fff; }
.situacoes { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 14px; }
.situacoes button { border: 1px solid var(--borda); background: none; border-radius: 99px; padding: 5px 13px; font: inherit; font-size: 12px; font-weight: 700; color: var(--texto-2); cursor: pointer; }
.situacoes button[aria-pressed='true'] { background: var(--marca); border-color: var(--marca); color: #fff; }
.lista .bloco { margin-bottom: 14px; }
.itens { max-height: 70vh; overflow-y: auto; padding-right: 4px; }
.lista .itens { margin-top: 10px; container-type: inline-size; }
.quadro { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; align-items: start; }
.proto .quadro .bloco { padding: 12px; border-top: 4px solid var(--destaque); }
.proto .quadro .agendado { border-top-color: var(--calc); }
.proto .quadro .realizado { border-top-color: var(--texto-087a08); }
.quadro .itens { display: flex; flex-direction: column; gap: 10px; margin-top: 10px; }
.quantos { font-size: 13px; font-weight: 400; }
.mais { flex: none; align-self: center; margin-top: 10px; }
.vazio { margin: 0; padding: 26px 12px; text-align: center; color: var(--texto-fraco); }
@media (max-width: 900px) { .quadro { grid-template-columns: minmax(0, 1fr); } }
</style>
