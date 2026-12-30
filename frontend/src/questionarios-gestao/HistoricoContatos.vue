<script setup>
// Histórico de um questionário: registra o que foi feito (não envia nada). Nota fica no histórico, mas não conta como contato.
import { computed, reactive, ref } from 'vue'
import { api } from '../api.js'
import { dataBr, hojeIso } from '../periodo.js'
import { pode } from '../sessao.js'
import { TIPOS_REGISTRO } from './dados.js'

const props = defineProps({ questionario: { type: Object, required: true } })
const emit = defineEmits(['proxima-acao'])

const podeIncluir = pode('gestao_questionarios', 'inclusao')
const podeCorrigir = pode('gestao_questionarios', 'alteracao')
const podeApagar = pode('gestao_questionarios', 'exclusao')

// Os mesmos limites do servidor (core/views_gestao_questionarios.py), para avisar antes de mandar
const EXTENSOES = ['pdf', 'png', 'jpg', 'jpeg', 'webp', 'doc', 'docx', 'xls', 'xlsx']
const LIMITE = 10 * 1024 * 1024
const MAXIMO = 5

const vazio = () => ({ tipo: '', data: hojeIso(), com: props.questionario.responsavelCampo, resumo: '', anexos: [], remover: [], proximaAcao: '', prazo: '' })
const form = reactive(vazio())
const erros = reactive({ tipo: '', data: '', resumo: '', anexo: '', geral: '' })
const editando = ref(null) // registro que está sendo corrigido
const gravando = ref(false)

const temRascunho = computed(() => !!(form.resumo.trim() || form.anexos.length || form.proximaAcao.trim() || form.prazo))
defineExpose({ temRascunho })

const registros = computed(() => [...props.questionario.historico].sort((a, b) => b.data.localeCompare(a.data) || b.id - a.id))
const contatos = computed(() => TIPOS_REGISTRO.filter((t) => t !== 'Nota')
  .map((tipo) => ({ tipo, total: props.questionario.historico.filter((r) => r.tipo === tipo).length })))

function anexar(evento) {
  erros.anexo = ''
  for (const arquivo of evento.target.files) {
    if (!EXTENSOES.includes(arquivo.name.split('.').pop().toLowerCase())) erros.anexo = `"${arquivo.name}": use PDF, imagem, Word ou Excel.`
    else if (arquivo.size > LIMITE) erros.anexo = `"${arquivo.name}" passa de 10 MB.`
    else if (form.anexos.length >= MAXIMO) erros.anexo = `No máximo ${MAXIMO} anexos por registro.`
    else form.anexos.push({ nome: arquivo.name, arquivo })
  }
  evento.target.value = ''
}

function tirarAnexo(i) {
  const [anexo] = form.anexos.splice(i, 1)
  if (anexo.id) form.remover.push(anexo.id) // já estava gravado: sai do servidor ao salvar a correção
}

function limpar() {
  editando.value = null
  Object.assign(form, vazio())
  Object.assign(erros, { tipo: '', data: '', resumo: '', anexo: '', geral: '' })
}

async function registrar() {
  erros.tipo = form.tipo ? '' : 'Escolha o tipo do registro.'
  erros.data = form.data ? '' : 'Informe a data.'
  erros.resumo = form.resumo.trim() ? '' : 'Escreva o resumo.'
  erros.geral = ''
  if (erros.tipo || erros.data || erros.resumo) return

  const dados = new FormData()
  for (const campo of ['tipo', 'data', 'com', 'resumo', 'proximaAcao', 'prazo']) dados.append(campo, form[campo])
  for (const a of form.anexos) if (a.arquivo) dados.append('anexos', a.arquivo)
  for (const id of form.remover) dados.append('remover', id)
  const proxima = {}
  if (form.proximaAcao.trim()) proxima.proximaAcao = form.proximaAcao.trim()
  if (form.prazo) proxima.prazo = form.prazo

  gravando.value = true
  try {
    // A resposta traz junto o histórico de alterações (a próxima ação e o prazo do registro entram nele)
    if (editando.value) {
      const { alteracoes, ...registro } = await api.gqCorrigir(editando.value.id, dados)
      Object.assign(editando.value, registro)
      props.questionario.alteracoes = alteracoes
    } else {
      const { empresaCodigo, codigo } = props.questionario
      const { alteracoes, ...registro } = await api.gqRegistrar(empresaCodigo, codigo, dados)
      props.questionario.historico.push(registro)
      props.questionario.alteracoes = alteracoes
    }
    if (Object.keys(proxima).length) emit('proxima-acao', proxima)
    limpar()
  } catch (e) {
    erros.geral = e.message
  } finally {
    gravando.value = false
  }
}

function corrigir(registro) {
  limpar()
  editando.value = registro
  Object.assign(form, { tipo: registro.tipo, data: registro.data, com: registro.com, resumo: registro.resumo,
    anexos: registro.anexos.map((a) => ({ ...a })) })
}

async function apagar(registro) {
  if (!window.confirm('Apagar este registro do histórico?')) return
  erros.geral = ''
  try {
    await api.gqApagar(registro.id)
    props.questionario.historico.splice(props.questionario.historico.indexOf(registro), 1)
    if (editando.value?.id === registro.id) limpar()
  } catch (e) {
    erros.geral = e.message
  }
}
</script>

<template>
  <form v-if="podeIncluir || editando" class="novo" @submit.prevent="registrar">
    <h3>{{ editando ? 'Corrigir registro' : 'Novo registro' }}</h3>
    <fieldset class="tipos">
      <legend>Tipo</legend>
      <label v-for="t in TIPOS_REGISTRO" :key="t" class="tipo" :class="{ marcado: form.tipo === t }">
        <input v-model="form.tipo" type="radio" name="tipo-registro" :value="t" />{{ t }}
      </label>
    </fieldset>
    <p v-if="erros.tipo" class="falha">{{ erros.tipo }}</p>
    <p v-if="form.tipo === 'Nota'" class="fraco nota">Nota fica no histórico, mas não conta como contato.</p>

    <div class="duas">
      <label>Data <input v-model="form.data" type="date" :max="hojeIso()" /><span v-if="erros.data" class="falha">{{ erros.data }}</span></label>
      <label>Com quem falou <input v-model="form.com" type="text" maxlength="150" /></label>
    </div>
    <label>Resumo <textarea v-model="form.resumo" rows="3" maxlength="2000"></textarea><span v-if="erros.resumo" class="falha">{{ erros.resumo }}</span></label>
    <div class="duas">
      <label>Próxima ação (opcional) <input v-model="form.proximaAcao" type="text" maxlength="2000" /></label>
      <label>Prazo (opcional) <input v-model="form.prazo" type="date" /></label>
    </div>

    <label class="anexo">Anexo (PDF, imagem, Word ou Excel, até 10 MB)
      <input type="file" multiple :accept="EXTENSOES.map((e) => '.' + e).join(',')" @change="anexar" />
    </label>
    <p v-if="erros.anexo" class="falha" role="alert">{{ erros.anexo }}</p>
    <ul v-if="form.anexos.length" class="arquivos">
      <li v-for="(a, i) in form.anexos" :key="a.id || `novo-${i}`">{{ a.nome }} <button type="button" :aria-label="`Remover ${a.nome}`" @click="tirarAnexo(i)">✕</button></li>
    </ul>
    <p class="fraco nota">Não anexe respostas ou listas com nome de funcionários.</p>

    <div class="acoes">
      <button v-if="editando || temRascunho" type="button" @click="limpar">Limpar</button>
      <button type="submit" class="primario" :disabled="gravando">{{ gravando ? 'Gravando…' : editando ? 'Salvar correção' : 'Registrar' }}</button>
    </div>
  </form>

  <p v-if="erros.geral" class="falha" role="alert">{{ erros.geral }}</p>
  <h3>Histórico</h3>
  <p class="fraco contagem">Contatos: <span v-for="c in contatos" :key="c.tipo">{{ c.tipo }} <b>{{ c.total }}</b></span></p>
  <p v-if="!registros.length" class="fraco">Nenhum registro ainda.</p>
  <ul class="linha-do-tempo">
    <li v-for="r in registros" :key="r.id">
      <div class="topo">
        <span class="selo" :class="{ neutro: r.tipo === 'Nota' }">{{ r.tipo }}</span>
        <span>{{ dataBr(r.data) }} · {{ r.autor }}<template v-if="r.com"> · com {{ r.com }}</template></span>
        <span v-if="r.editado" class="fraco">(editado)</span>
        <span class="botoes">
          <button v-if="podeCorrigir" type="button" @click="corrigir(r)">Corrigir</button>
          <button v-if="podeApagar" type="button" @click="apagar(r)">Apagar</button>
        </span>
      </div>
      <p>{{ r.resumo }}</p>
      <ul v-if="r.anexos.length" class="arquivos"><li v-for="a in r.anexos" :key="a.id"><a :href="api.urlGqAnexo(a.id)" download>{{ a.nome }}</a></li></ul>
    </li>
  </ul>
</template>

<style scoped>
.novo { display: flex; flex-direction: column; gap: 10px; border: 1px solid var(--borda); border-radius: 12px; padding: 14px; margin-bottom: 18px; }
h3 { margin: 0 0 4px; }
label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--texto-2); }
input, textarea { width: 100%; font-size: 14px; color: var(--texto); }
textarea { resize: vertical; font: inherit; padding: 7px 10px; border: 1px solid var(--borda); border-radius: 8px; background: var(--superficie); }
.duas { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
@media (max-width: 520px) { .duas { grid-template-columns: minmax(0, 1fr); } }
.tipos { display: flex; flex-wrap: wrap; gap: 8px; border: none; margin: 0; padding: 0; }
.tipos legend { font-size: 12px; color: var(--texto-2); padding: 0; margin-bottom: 4px; }
.tipo { flex-direction: row; align-items: center; gap: 6px; border: 1px solid var(--borda); border-radius: 99px; padding: 5px 12px; cursor: pointer; font-size: 13px; }
.tipo input { width: auto; }
.tipo.marcado { border-color: var(--destaque); background: var(--apoio-fundo); color: var(--destaque); font-weight: 700; }
.falha { margin: 0; color: var(--texto-a72b2b); font-size: 12px; font-weight: 600; }
.nota, .contagem { margin: 0; font-size: 12px; }
.contagem { margin-bottom: 8px; }
.contagem span { margin-left: 10px; }
.arquivos { display: flex; flex-wrap: wrap; gap: 6px; list-style: none; margin: 0; padding: 0; }
.arquivos li { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; background: var(--superficie-2); border-radius: 99px; padding: 3px 10px; }
.arquivos button { border: none; background: none; padding: 0 2px; font-size: 11px; }
.acoes { display: flex; justify-content: flex-end; gap: 8px; }
.linha-do-tempo { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.linha-do-tempo > li { border: 1px solid var(--borda); border-radius: 10px; padding: 10px 12px; }
.linha-do-tempo p { margin: 6px 0; font-size: 13px; white-space: pre-line; }
.topo { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px; }
.selo { font-weight: 700; padding: 2px 9px; border-radius: 99px; background: var(--apoio-fundo); color: var(--destaque); }
.selo.neutro { background: var(--superficie-2); color: var(--texto-2); }
.botoes { margin-left: auto; display: flex; gap: 6px; }
.botoes button { font-size: 11px; padding: 2px 8px; }
</style>
