<script setup>
// Treinamento de uso do sistema dado a uma clínica credenciada: fica à parte dos treinamentos das instituições
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { api } from '../api.js'
import Autocompletar from '../components/Autocompletar.vue'
import { dataBr, hojeIso } from '../periodo.js'
import { pode } from '../sessao.js'
import Campo from './componentes/Campo.vue'
import Chips from './componentes/Chips.vue'
import ColarArquivo from './componentes/ColarArquivo.vue'
import FaixaAviso from './componentes/FaixaAviso.vue'
import Icone from './componentes/Icone.vue'
import { mensagemDe, nomeBusca, opcoes } from './dados.js'

const vazio = () => ({ clinica_codigo: '', clinica_nome: '', assunto: '', data: '', horario: '', instrutor: opcoes.nome, participantes: [] })
const form = reactive(vazio())
const erros = reactive({})
const clinicas = ref([])
const ultimos = ref([])
const assuntoPadrao = ref('')
const digitar = ref(false) // a clínica não está na lista do SOC
const arquivo = ref(null)
const nome = ref('')
const erroNome = ref('')
const confirmacao = ref('')
const falha = ref('')
const salvando = ref(false)

const opcoesClinicas = computed(() => clinicas.value.map((c) => ({ valor: c.codigo, rotulo: c.local ? `${c.nome} · ${c.local}` : c.nome })))

async function carregar() {
  try {
    const dados = await api.homClinicas()
    clinicas.value = dados.clinicas
    ultimos.value = dados.ultimos
    assuntoPadrao.value = dados.assunto
    if (!form.assunto) form.assunto = dados.assunto
    if (!dados.clinicas.length) digitar.value = true
  } catch (e) {
    falha.value = mensagemDe(e)
  }
}
carregar()
watch(() => opcoes.nome, (n) => { if (!form.instrutor) form.instrutor = n })
// O erro de um campo some assim que ele é preenchido
for (const campo of ['assunto', 'data', 'instrutor']) watch(() => form[campo], (v) => { if (v) erros[campo] = '' })
watch(() => [form.clinica_codigo, form.clinica_nome], ([a, b]) => { if (a || b) erros.clinica = '' })

function trocarModo() {
  digitar.value = !digitar.value
  form.clinica_codigo = ''
  form.clinica_nome = ''
}
function adicionar() {
  const novo = nome.value.trim().replace(/\s+/g, ' ')
  if (!novo) return
  if (form.participantes.some((p) => nomeBusca(p) === nomeBusca(novo))) {
    erroNome.value = `"${novo}" já está na lista.`
    return
  }
  form.participantes.push(novo)
  nome.value = ''
  erroNome.value = ''
  erros.participantes = ''
}

async function salvar() {
  confirmacao.value = ''
  falha.value = ''
  adicionar() // nome digitado e ainda sem Enter entra na lista
  Object.assign(erros, {
    clinica: form.clinica_codigo || form.clinica_nome.trim() ? '' : 'Escolha a clínica.',
    assunto: form.assunto.trim() ? '' : 'Informe o assunto.',
    instrutor: form.instrutor ? '' : 'Escolha quem realizou.',
    data: !form.data ? 'Informe a data.' : form.data > hojeIso() ? 'A data não pode ser futura.' : '',
    participantes: form.participantes.length ? '' : 'Adicione pelo menos um participante.',
  })
  if (Object.values(erros).some(Boolean)) {
    await nextTick()
    document.querySelector('.proto [aria-invalid="true"]')?.focus()
    return
  }
  salvando.value = true
  try {
    const { id } = await api.homSalvarClinica(form)
    confirmacao.value = 'Treinamento da clínica salvo.'
    if (arquivo.value) {
      try {
        await api.homAnexarClinica(id, arquivo.value)
        confirmacao.value += ' Comprovante anexado.'
      } catch (e) {
        falha.value = `O treinamento foi salvo, mas o comprovante não: ${mensagemDe(e)} Anexe em Consultar treinamentos.`
      }
    } else {
      confirmacao.value += ' Ficou sem comprovante.'
    }
    Object.assign(form, vazio(), { assunto: assuntoPadrao.value })
    arquivo.value = null
    await carregar()
  } catch (e) {
    falha.value = mensagemDe(e)
  } finally {
    salvando.value = false
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }
}
</script>

<template>
  <FaixaAviso v-if="confirmacao" fechavel class="aviso" @fechar="confirmacao = ''">{{ confirmacao }}</FaixaAviso>
  <FaixaAviso v-if="falha" tom="alerta" class="aviso">{{ falha }}</FaixaAviso>

  <div class="colunas">
    <form class="h-cartao formulario" novalidate @submit.prevent="salvar">
      <section><slot /></section>

      <section aria-label="Clínica e treinamento">
        <div class="grade">
          <div class="clinica">
            <Campo v-if="digitar" v-slot="{ atributos }" rotulo="Nome da clínica" :erro="erros.clinica">
              <input v-bind="atributos" v-model="form.clinica_nome" type="text" maxlength="255" />
            </Campo>
            <Campo v-else rotulo="Clínica credenciada" :erro="erros.clinica">
              <Autocompletar v-model="form.clinica_codigo" :opcoes="opcoesClinicas" vazio="Selecione a clínica" rotulo="Clínica credenciada" limpavel />
            </Campo>
            <button v-if="clinicas.length" type="button" class="troca" @click="trocarModo">{{ digitar ? 'Escolher da lista' : 'Não está na lista' }}</button>
          </div>
          <Campo v-slot="{ atributos }" rotulo="Assunto" :erro="erros.assunto">
            <input v-bind="atributos" v-model="form.assunto" type="text" maxlength="150" />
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

      <section aria-labelledby="parte-clinica-quem">
        <h2 id="parte-clinica-quem" class="h-titulo"><span class="h-icone"><Icone nome="grupo" /></span>Quem foi treinado</h2>
        <div class="participantes">
          <Chips :itens="form.participantes" @remover="(n) => form.participantes.splice(n, 1)" />
          <div class="novo-nome">
            <input v-model="nome" type="text" aria-label="Nome do participante" placeholder="Nome do participante"
                   :aria-invalid="erroNome || erros.participantes ? 'true' : undefined" @keydown.enter.prevent="adicionar" />
            <span class="fraco">Enter adiciona</span>
          </div>
          <p v-if="erroNome || erros.participantes" class="h-erro-campo">{{ erroNome || erros.participantes }}</p>
        </div>
      </section>

      <section>
        <div class="comprovante">
          <span>Comprovante (print da chamada ou PDF, opcional)</span>
          <ColarArquivo v-model="arquivo" na-pagina />
        </div>
      </section>

      <div class="acoes">
        <button v-if="pode('registro_treinamento', 'inclusao')" type="submit" class="h-botao primario" :disabled="salvando">
          <Icone nome="ok" :tamanho="16" />{{ salvando ? 'Salvando…' : 'Salvar treinamento' }}
        </button>
        <p v-else class="fraco">Seu acesso a esta tela permite apenas consultar.</p>
      </div>
    </form>

    <aside class="h-cartao ultimos" aria-labelledby="titulo-ultimas-clinicas">
      <h2 id="titulo-ultimas-clinicas" class="h-titulo"><span class="h-icone"><Icone nome="relogio" /></span>Últimas clínicas</h2>
      <p v-if="!ultimos.length" class="fraco">Nenhum treinamento registrado ainda.</p>
      <ul v-else>
        <li v-for="t in ultimos" :key="t.id">
          <b>{{ t.clinica }}</b>
          <span>{{ t.assunto }}</span>
          <small class="fraco">{{ dataBr(t.data) }} · {{ t.participantes.length }} participante(s) · {{ t.instrutor }}</small>
        </li>
      </ul>
    </aside>
  </div>
</template>

<style scoped>
.aviso { margin-bottom: 18px; }
.colunas { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 18px; align-items: start; }
@media (max-width: 1180px) { .colunas { grid-template-columns: minmax(0, 1fr); } }
.formulario { display: flex; flex-direction: column; padding-top: 6px; padding-bottom: 18px; }
.formulario section { padding: 10px 0 12px; border-bottom: 1px solid var(--borda); }
.formulario h2 { margin-bottom: 10px; }
.grade { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px 16px; align-items: start; }
.grade > * { grid-column: span 2; min-width: 0; }
.grade > :nth-child(-n+2) { grid-column: span 3; }
@media (max-width: 640px) { .grade > *, .grade > :nth-child(-n+2) { grid-column: 1 / -1; } }
.troca { background: none; border: 0; padding: 4px 0 0; color: var(--destaque); font-weight: 700; font-size: 12px; cursor: pointer; }
.participantes { display: flex; flex-direction: column; align-items: flex-start; gap: 10px; }
.novo-nome { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; font-size: 12px; }
.novo-nome input { width: 280px; max-width: 100%; }
.comprovante { display: flex; flex-direction: column; gap: 6px; font-size: 13px; font-weight: 600; }
.acoes { display: flex; justify-content: flex-end; padding-top: 12px; }
.ultimos ul { list-style: none; margin: 14px 0 0; padding: 0; }
.ultimos li { display: flex; flex-direction: column; gap: 2px; padding: 11px 0; border-top: 1px solid var(--borda); font-size: 13px; }
</style>
