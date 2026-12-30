<script setup>
// Painel lateral de um questionário: Histórico (cada alteração dos campos, com quem e quando), Detalhes (seções A a E,
// com rascunho e "Salvar"; as escolhas começam em branco) e Acompanhamento (contatos e notas com anexos).
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { api } from '../api.js'
import { dataBr } from '../periodo.js'
import { pode } from '../sessao.js'
import {
  corDoResultado, PLANO_ACAO, prazoVencido, PRIORIDADES, REAPLICACAO, resultado, SITUACOES, STATUS_PROCESSO, VALIDACAO,
} from './dados.js'
import HistoricoContatos from './HistoricoContatos.vue'

const props = defineProps({ questionario: { type: Object, required: true } })
const emit = defineEmits(['fechar'])
const podeAlterar = pode('gestao_questionarios', 'alteracao')

const CAMPOS = ['prorrogado', 'reenvio', 'acompanhado', 'responsavelCampo', 'contatoCampo', 'responsavelUnidade',
  'validacao', 'reaplicacao', 'status', 'plano', 'prioridade', 'motivo', 'proximaAcao', 'prazo']
const copiar = () => Object.fromEntries(CAMPOS.map((c) => [c, props.questionario[c]]))
const rascunho = reactive(copiar())
const alterado = computed(() => CAMPOS.some((c) => rascunho[c] !== props.questionario[c]))
const vencido = computed(() => prazoVencido(rascunho))
const pct = computed(() => resultado(props.questionario))

const salvo = ref(false)
const salvando = ref(false)
const erro = ref('')
watch(rascunho, () => { if (alterado.value) salvo.value = false })
async function salvar() {
  const q = props.questionario
  // Só vai o que mudou: o que outra pessoa preencheu nos outros campos não é sobrescrito
  const mudancas = Object.fromEntries(CAMPOS.filter((c) => rascunho[c] !== q[c]).map((c) => [c, rascunho[c]]))
  salvando.value = true
  erro.value = ''
  try {
    const { alteracoes, ...gravado } = await api.gqSalvar(q.empresaCodigo, q.codigo, mudancas)
    Object.assign(q, gravado, { alteracoes })
    Object.assign(rascunho, gravado)
    salvo.value = true
  } catch (e) {
    erro.value = e.message
  } finally {
    salvando.value = false
  }
}
const aba = ref('detalhes')
const historico = ref(null)
// Próxima ação informada em um registro do histórico já foi gravada junto com ele
function aplicarProximaAcao(campos) {
  Object.assign(props.questionario, campos)
  Object.assign(rascunho, campos)
}

// ✕, Esc e clique fora: avisa antes de perder o que foi digitado
const perguntar = () => window.confirm('Descartar as alterações que não foram salvas?')
function tentarFechar() {
  if ((!alterado.value && !historico.value?.temRascunho) || perguntar()) emit('fechar')
}
// "Cancelar" já é descartar os detalhes; só pergunta se houver um registro do histórico começado
function cancelar() {
  if (!historico.value?.temRascunho || perguntar()) emit('fechar')
}

const botaoFechar = ref(null)
const aoTeclar = (e) => { if (e.key === 'Escape') tentarFechar() }
let focoAnterior = null
onMounted(() => {
  focoAnterior = document.activeElement
  window.addEventListener('keydown', aoTeclar)
  botaoFechar.value.focus()
})
onUnmounted(() => {
  window.removeEventListener('keydown', aoTeclar)
  focoAnterior?.focus?.()
})
</script>

<template>
  <div class="fundo" @mousedown.self="tentarFechar">
    <aside class="painel" role="dialog" aria-modal="true" aria-labelledby="titulo-detalhes">
      <header>
        <div>
          <h2 id="titulo-detalhes">{{ questionario.nome }}</h2>
          <p class="subtitulo">{{ questionario.empresa }} · código {{ questionario.codigo }} · {{ questionario.modelo }}</p>
          <p class="resumo">
            <span class="pill" :class="SITUACOES[questionario.situacao][1]">{{ SITUACOES[questionario.situacao][0] }}</span>
            {{ questionario.respondidos }} de {{ questionario.enviados }} responderam
            <span v-if="pct !== null" class="pill" :class="corDoResultado(pct)">{{ Math.round(pct) }}%</span>
          </p>
        </div>
        <button ref="botaoFechar" type="button" aria-label="Fechar detalhes" @click="tentarFechar">✕</button>
      </header>

      <div class="abas" role="tablist">
        <button type="button" role="tab" :aria-selected="aba === 'alteracoes'" :class="{ ativa: aba === 'alteracoes' }" @click="aba = 'alteracoes'">Histórico</button>
        <button type="button" role="tab" :aria-selected="aba === 'detalhes'" :class="{ ativa: aba === 'detalhes' }" @click="aba = 'detalhes'">Detalhes</button>
        <button type="button" role="tab" :aria-selected="aba === 'historico'" :class="{ ativa: aba === 'historico' }" @click="aba = 'historico'">
          Acompanhamento ({{ questionario.historico.length }})
        </button>
      </div>

      <div v-show="aba === 'alteracoes'" class="secoes">
        <p v-if="!questionario.alteracoes?.length" class="fraco">Nenhuma alteração registrada.</p>
        <ul v-else class="alteracoes">
          <li v-for="a in questionario.alteracoes" :key="a.id">
            <span class="fraco quando">{{ dataBr(a.data) }} {{ a.hora }}</span>
            <div>
              <b>{{ a.campo }}</b> <span class="fraco">· {{ a.autor }}</span>
              <div class="valores"><s v-if="a.antes" class="fraco">{{ a.antes }}</s><span v-else class="fraco">(em branco)</span>
                → <b v-if="a.depois">{{ a.depois }}</b><span v-else class="fraco">(em branco)</span></div>
            </div>
          </li>
        </ul>
      </div>

      <div v-show="aba === 'historico'" class="secoes historico">
        <HistoricoContatos ref="historico" :questionario="questionario" @proxima-acao="aplicarProximaAcao" />
      </div>

      <form v-show="aba === 'detalhes'" @submit.prevent="salvar">
        <div class="secoes">
          <fieldset :disabled="!podeAlterar">
            <legend>A. Período e aplicação</legend>
            <div class="leitura">Data inicial <span>{{ dataBr(questionario.inicio) }}</span></div>
            <div class="leitura">Data fim <span>{{ dataBr(questionario.fim) }}</span></div>
            <label>Prorrogado
              <select v-model="rascunho.prorrogado">
                <option value="">Selecione</option>
                <option :value="false">Não</option>
                <option :value="true">Sim</option>
              </select>
            </label>
            <label>Data de reenvio <input v-model="rascunho.reenvio" type="date" /></label>
          </fieldset>

          <fieldset :disabled="!podeAlterar">
            <legend>B. Acompanhamento do suporte</legend>
            <label class="largo">Acompanhamento do suporte
              <select v-model="rascunho.acompanhado">
                <option value="">Selecione</option>
                <option :value="false">Não acompanhado</option>
                <option :value="true">Acompanhado</option>
              </select>
            </label>
            <label>Responsável do campo <input v-model="rascunho.responsavelCampo" type="text" placeholder="Quem responde pela instituição" /></label>
            <label>Contato do responsável <input v-model="rascunho.contatoCampo" type="text" placeholder="E-mail ou telefone" /></label>
            <label class="largo">Responsável da unidade <input v-model="rascunho.responsavelUnidade" type="text" placeholder="Pessoa da equipe que fiscaliza o processo" /></label>
          </fieldset>

          <fieldset :disabled="!podeAlterar">
            <legend>C. Validação do questionário</legend>
            <label>Questionário correto?
              <select v-model="rascunho.validacao"><option value="">Selecione</option><option v-for="o in VALIDACAO" :key="o">{{ o }}</option></select>
            </label>
            <label>Precisa de reaplicação?
              <select v-model="rascunho.reaplicacao"><option value="">Selecione</option><option v-for="o in REAPLICACAO" :key="o">{{ o }}</option></select>
            </label>
          </fieldset>

          <fieldset :disabled="!podeAlterar">
            <legend>D. Gestão do processo</legend>
            <label>Status do processo
              <select v-model="rascunho.status"><option value="">Selecione</option><option v-for="o in STATUS_PROCESSO" :key="o">{{ o }}</option></select>
            </label>
            <label>Plano de ação
              <select v-model="rascunho.plano"><option value="">Selecione</option><option v-for="o in PLANO_ACAO" :key="o">{{ o }}</option></select>
            </label>
          </fieldset>

          <fieldset :disabled="!podeAlterar">
            <legend>E. Priorização e planejamento</legend>
            <label>Prioridade
              <select v-model="rascunho.prioridade"><option value="">Selecione</option><option v-for="(rotulo, chave) in PRIORIDADES" :key="chave" :value="chave">{{ rotulo }}</option></select>
            </label>
            <label>Prazo <input v-model="rascunho.prazo" type="date" :class="{ atrasado: vencido }" />
              <span v-if="vencido" class="aviso">Prazo vencido</span>
            </label>
            <label class="largo">Motivo <textarea v-model="rascunho.motivo" rows="2"></textarea></label>
            <label class="largo">Próxima ação <textarea v-model="rascunho.proximaAcao" rows="2"></textarea></label>
          </fieldset>
        </div>

        <footer>
          <span v-if="erro" class="falha" role="alert">{{ erro }}</span>
          <span v-else-if="salvo" class="confirmacao" role="status">Alterações salvas.</span>
          <span v-else-if="alterado" class="fraco">Há alterações não salvas.</span>
          <span v-else-if="!podeAlterar" class="fraco">Seu acesso não permite alterar estes campos.</span>
          <button type="button" @click="cancelar">{{ alterado ? 'Cancelar' : 'Fechar' }}</button>
          <button v-if="podeAlterar" type="submit" class="primario" :disabled="!alterado || salvando">{{ salvando ? 'Salvando…' : 'Salvar' }}</button>
        </footer>
      </form>
    </aside>
  </div>
</template>

<style scoped>
.fundo { position: fixed; inset: 0; z-index: 50; background: rgba(0, 0, 0, .35); display: flex; justify-content: flex-end; }
.painel { width: min(600px, 100%); height: 100%; display: flex; flex-direction: column; background: var(--superficie); box-shadow: -8px 0 30px rgba(0, 0, 0, .2); }
header { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; padding: 18px 22px 12px; border-bottom: 1px solid var(--borda); }
.subtitulo { margin-bottom: 8px; }
.resumo { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 0; font-size: 13px; }
form { flex: 1; min-height: 0; display: flex; flex-direction: column; }
.secoes { flex: 1; min-height: 0; overflow-y: auto; padding: 16px 22px; display: flex; flex-direction: column; gap: 14px; }
.historico { display: block; }
.alteracoes { list-style: none; margin: 0; padding: 0; }
.alteracoes li { display: grid; grid-template-columns: 118px minmax(0, 1fr); gap: 12px; padding: 10px 0; border-top: 1px solid var(--borda); font-size: 13px; }
.alteracoes li:first-child { border-top: none; }
.quando { font-size: 12.5px; }
.valores { margin-top: 3px; overflow-wrap: anywhere; }
.abas { display: flex; gap: 4px; padding: 0 22px; border-bottom: 1px solid var(--borda); }
.abas button { border: none; border-bottom: 3px solid transparent; border-radius: 0; background: none; padding: 8px 12px; color: var(--texto-2); }
.abas button.ativa { border-bottom-color: var(--destaque); color: var(--destaque); font-weight: 700; }
fieldset { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 14px; margin: 0; padding: 12px 14px 14px;
  border: 1px solid var(--borda); border-radius: 12px; }
legend { padding: 0 6px; font-weight: 700; font-size: 14px; color: var(--destaque); }
label, .leitura { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--texto-2); }
label > input, label > select, label > textarea, .leitura span { width: 100%; font-size: 14px; color: var(--texto); }
.leitura span { padding: 7px 0; }
textarea { resize: vertical; font: inherit; padding: 7px 10px; border: 1px solid var(--borda); border-radius: 8px; background: var(--superficie); }
.largo { grid-column: 1 / -1; }
.atrasado { border-color: var(--texto-a72b2b); }
.aviso { color: var(--texto-a72b2b); font-weight: 700; }
footer { display: flex; justify-content: flex-end; align-items: center; flex-wrap: wrap; gap: 10px; padding: 12px 22px; border-top: 1px solid var(--borda); }
footer span { margin-right: auto; font-size: 13px; }
footer button:disabled { opacity: .45; cursor: default; }
.confirmacao { color: var(--texto-087a08); font-weight: 600; }
.falha { color: var(--texto-a72b2b); font-weight: 600; }
.pill { display: inline-flex; font-size: 12px; font-weight: 700; padding: 2px 9px; border-radius: 99px; white-space: nowrap; }
.pill.ok { background: var(--fundo-e5f5e5); color: var(--texto-087a08); }
.pill.at { background: var(--fundo-fff4d6); color: var(--texto-8a5c00); }
.pill.cr { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); }
.pill.cz { background: var(--superficie-2); color: var(--texto-2); }
.pill.az { background: var(--apoio-fundo); color: var(--destaque); }
@media (max-width: 520px) { fieldset { grid-template-columns: minmax(0, 1fr); } }
</style>
