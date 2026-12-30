<script setup>
// Uma chamada da agenda, como linha da lista ou como cartão do quadro. Agendar e reagendar acontecem aqui dentro.
import { computed, nextTick, reactive, ref } from 'vue'
import { api } from '../../api.js'
import Autocompletar from '../../components/Autocompletar.vue'
import { dataBr, hojeIso } from '../../periodo.js'
import { pode, telaLiberada } from '../../sessao.js'
import { mensagemDe, opcoes } from '../dados.js'
import Campo from './Campo.vue'
import Comprovante from './Comprovante.vue'
import ListaMarcar from './ListaMarcar.vue'
import Selo from './Selo.vue'

const props = defineProps({ linha: { type: Object, required: true }, cartao: { type: Boolean, default: false } })
const emit = defineEmits(['mudou'])

const podeAlterar = computed(() => pode('registro_treinamento', 'inclusao'))
const dia = computed(() => new Date(`${props.linha.data}T12:00`).toLocaleDateString('pt-BR', { weekday: 'long' }))
const situacao = computed(() => ({
  previsto: ['info', 'Previsto'], agendado: ['revisao', 'Agendado'], realizado: ['ok', 'Realizado'],
})[props.linha.situacao])
const unidades = computed(() => props.linha.unidades.slice(0, 3).join(', '))
const outras = computed(() => props.linha.unidades.slice(3))
// A partir do dia do treinamento: leva ao registro já preenchido
const chegouODia = computed(() => props.linha.data <= hojeIso())
const registrar = computed(() => ({ path: '/treinamentos/registrar',
  query: { volta: 'agenda', empresa: props.linha.empresa_codigo, previsoes: props.linha.previsoes.join(',') } }))

// Formulário: "agendar" (a unidade confirmou) ou "reagendar"
const modo = ref('')
const novo = reactive({ data: '', horario: '', instrutor: '', confirmada: false, unidades: [], treinamentos: [] })
const salvando = ref(false)
const formulario = ref(null)
const falha = ref('')
const unicos = (campo) => [...new Set(props.linha.itens.map((i) => i[campo]))].sort().map((v) => ({ valor: v, rotulo: v }))
const opcoesUnidades = computed(() => unicos('unidade'))
const opcoesTreinamentos = computed(() => unicos('treinamento'))

function abrir(qual) {
  falha.value = ''
  if (modo.value === qual) return (modo.value = '')
  const l = props.linha
  Object.assign(novo, { data: l.atrasado ? '' : l.data, horario: l.horario, instrutor: l.instrutor, confirmada: false,
    unidades: opcoesUnidades.value.map((o) => o.valor), treinamentos: opcoesTreinamentos.value.map((o) => o.valor) })
  modo.value = qual
  // A lista tem rolagem própria: sem isso o formulário pode abrir fora da vista
  nextTick(() => formulario.value?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }))
}

async function agir(acao) {
  falha.value = ''
  salvando.value = true
  try {
    await acao()
    modo.value = ''
  } catch (e) {
    falha.value = mensagemDe(e)
  } finally {
    salvando.value = false
    emit('mudou')
  }
}
const desfazer = () => agir(() => api.homConfirmarData(props.linha.previsoes, false))
// Cartão que já existe é reenviado por ele; o que ainda não existe, pelas previsões da linha
const enviar = () => agir(() => api.homEnviarAsana(props.linha.asana.cartao
  ? { cartao: props.linha.asana.cartao } : { previsoes: props.linha.previsoes }))
function salvar() {
  if (!novo.data) return (falha.value = 'Informe a data.')
  const previsoes = props.linha.itens.filter((i) => novo.unidades.includes(i.unidade) && novo.treinamentos.includes(i.treinamento))
    .map((i) => i.id)
  if (!previsoes.length) return (falha.value = 'Marque pelo menos um treinamento.')
  agir(() => api.homReagendar({ previsoes, data: novo.data, horario: novo.horario, instrutor: novo.instrutor,
    confirmada: modo.value === 'agendar' || novo.confirmada }))
}
</script>

<template>
  <article class="chamada" :class="[cartao ? 'cartao-chamada' : 'linha', linha.situacao, { atrasado: linha.atrasado }]">
    <div class="quando">
      <b class="numero">{{ dataBr(linha.data) }}<template v-if="linha.horario"> · {{ linha.horario }}</template></b>
      <span class="fraco dia">{{ dia }}</span>
    </div>
    <div class="oque">
      <b>{{ linha.empresa }}</b>
      <span>{{ unidades }}<span v-if="outras.length" class="etiqueta" :title="outras.join(', ')">+{{ outras.length }}</span></span>
      <div class="etiquetas"><span v-for="t in linha.treinamentos" :key="t" class="etiqueta">{{ t }}</span></div>
      <small class="fraco">{{ linha.instrutor || 'Sem responsável' }}</small>
      <div v-if="linha.asana" class="asana">
        <template v-if="linha.asana.falta">
          <span class="falta" :title="linha.asana.erro">Falta enviar ao Asana</span>
          <button v-if="podeAlterar" type="button" class="h-botao pequeno" :disabled="salvando" @click="enviar">Enviar</button>
        </template>
        <a v-if="linha.asana.url" :href="linha.asana.url" target="_blank" rel="noopener">Ver no Asana</a>
      </div>
    </div>
    <div class="selos">
      <Selo v-if="linha.atrasado" tom="ocioso">Atrasado</Selo>
      <Selo :tom="situacao[0]">{{ situacao[1] }}</Selo>
    </div>
    <div class="acoes">
      <Comprovante v-if="linha.situacao === 'realizado'" :comprovantes="linha.comprovantes" :registros="linha.registros"
                   :falta="linha.sem_comprovante" @mudou="emit('mudou')" @erro="falha = $event" />
      <template v-else-if="podeAlterar">
        <router-link v-if="chegouODia && telaLiberada('registro_treinamento')" :to="registrar" class="h-botao pequeno primario ir">Registrar como realizado</router-link>
        <button v-if="linha.situacao === 'previsto'" type="button" class="h-botao pequeno" :class="{ primario: !chegouODia }" :aria-expanded="modo === 'agendar'" @click="abrir('agendar')">Agendar</button>
        <button v-else type="button" class="h-botao pequeno" :disabled="salvando" @click="desfazer">Desfazer confirmação</button>
        <button type="button" class="h-botao pequeno" :aria-expanded="modo === 'reagendar'" @click="abrir('reagendar')">Reagendar</button>
      </template>
    </div>

    <p v-if="falha" class="h-erro-campo falha" role="alert">{{ falha }}</p>
    <form v-if="modo" ref="formulario" class="formulario" novalidate @submit.prevent="salvar">
      <Campo v-slot="{ atributos }" rotulo="Data">
        <input v-bind="atributos" v-model="novo.data" type="date" :min="hojeIso()" />
      </Campo>
      <Campo v-slot="{ atributos }" rotulo="Horário (opcional)">
        <input v-bind="atributos" v-model="novo.horario" type="time" />
      </Campo>
      <Campo rotulo="Quem vai realizar">
        <Autocompletar v-model="novo.instrutor" :opcoes="opcoes.instrutores" vazio="Selecione a pessoa" rotulo="Quem vai realizar" />
      </Campo>
      <ListaMarcar v-if="opcoesUnidades.length > 1" v-model="novo.unidades" titulo="Unidades" todos="Marcar todas" :itens="opcoesUnidades" />
      <ListaMarcar v-if="opcoesTreinamentos.length > 1" v-model="novo.treinamentos" titulo="Treinamentos" :itens="opcoesTreinamentos" />
      <label v-if="modo === 'reagendar'" class="confirmada"><input v-model="novo.confirmada" type="checkbox" />A unidade já confirmou</label>
      <div class="fim">
        <button type="button" class="h-botao" @click="modo = ''">Fechar</button>
        <button type="submit" class="h-botao primario" :disabled="salvando">{{ salvando ? 'Salvando…' : modo === 'agendar' ? 'Agendar' : 'Salvar' }}</button>
      </div>
    </form>
  </article>
</template>

<style scoped>
.chamada { font-size: 13px; }
.linha { display: grid; grid-template-columns: 140px minmax(0, 1fr) 170px 390px; gap: 10px 14px; align-items: center; padding: 12px; border-top: 1px solid var(--borda); }
.linha.atrasado { background: var(--fundo-fbe7e7); box-shadow: inset 4px 0 0 var(--texto-a72b2b); }
.cartao-chamada { display: flex; flex-direction: column; gap: 10px; padding: 12px; background: var(--superficie); border: 1px solid var(--borda); border-left: 4px solid var(--destaque); border-radius: 10px; }
.cartao-chamada.agendado { border-left-color: var(--calc); }
.cartao-chamada.realizado { border-left-color: var(--texto-087a08); }
.cartao-chamada.atrasado { background: var(--fundo-fbe7e7); border-left-color: var(--texto-a72b2b); }
.quando, .oque { display: flex; flex-direction: column; gap: 4px; }
.asana { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px; }
.falta { color: var(--texto-a72b2b); font-weight: 700; }
.dia::first-letter { text-transform: uppercase; }
.etiquetas { display: flex; flex-wrap: wrap; gap: 4px; }
.etiqueta { display: inline-block; font-size: 11px; padding: 2px 8px; border: 1px solid var(--borda); border-radius: 6px; background: var(--superficie); }
.oque > span > .etiqueta { margin-left: 6px; }
.selos { display: flex; flex-wrap: wrap; gap: 6px; }
.acoes { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.cartao-chamada .acoes { justify-content: flex-start; }
.proto .ir { border: 1px solid var(--marca); border-radius: 8px; text-decoration: none; }
.proto .ir:hover { color: var(--destaque-texto); }
.falha, .formulario { grid-column: 1 / -1; }
.formulario { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px 14px; align-items: start; padding-top: 10px; border-top: 1px dashed var(--borda); }
.cartao-chamada .formulario { grid-template-columns: minmax(0, 1fr); }
.confirmada { display: flex; align-items: center; gap: 8px; min-height: 40px; }
.proto .confirmada input { width: auto; }
.fim { grid-column: 1 / -1; display: flex; justify-content: flex-end; gap: 8px; }
/* Pela largura da lista, e não da janela: o menu aberto ou recolhido muda o espaço */
@container (max-width: 1000px) {
  .linha { grid-template-columns: minmax(0, 1fr); }
  .linha .acoes { justify-content: flex-start; }
}
</style>
