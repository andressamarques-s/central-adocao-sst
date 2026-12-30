<script setup>
// Treinamentos dados às clínicas credenciadas
import { computed, ref } from 'vue'
import { api } from '../api.js'
import { dataBr } from '../periodo.js'
import { pode } from '../sessao.js'
import ColarArquivo from './componentes/ColarArquivo.vue'
import FaixaAviso from './componentes/FaixaAviso.vue'
import Selo from './componentes/Selo.vue'
import Tabela from './componentes/Tabela.vue'
import { mensagemDe, nomeBusca } from './dados.js'

const linhas = ref([])
const busca = ref('')
const carregando = ref(true)
const falha = ref('')
const anexando = ref(null) // id do registro que está recebendo o arquivo
const podeAnexar = computed(() => pode('registro_treinamento', 'inclusao'))
const podeCancelar = computed(() => pode('consulta_treinamentos', 'exclusao'))
const colunas = computed(() => [
  { id: 'clinica', rotulo: 'Clínica' }, { id: 'assunto', rotulo: 'Assunto' }, { id: 'data', rotulo: 'Data' },
  { id: 'instrutor', rotulo: 'Quem realizou' }, { id: 'participantes', rotulo: 'Participantes' }, { id: 'comprovante', rotulo: 'Comprovante' },
  ...(podeCancelar.value ? [{ id: 'acoes', rotulo: '' }] : []),
])
const filtradas = computed(() => {
  const termo = nomeBusca(busca.value)
  return linhas.value.filter((t) => !termo || [t.clinica, t.assunto, t.instrutor].some((v) => nomeBusca(v).includes(termo)))
})

async function carregar() {
  try {
    linhas.value = await api.homClinicasTreinadas()
    falha.value = ''
  } catch (e) {
    falha.value = mensagemDe(e)
  } finally {
    carregando.value = false
  }
}
carregar()

async function anexar(linha, arquivo) {
  if (!arquivo) return
  try {
    await api.homAnexarClinica(linha.id, arquivo)
    anexando.value = null
    await carregar()
  } catch (e) {
    falha.value = mensagemDe(e)
  }
}
async function cancelar(linha) {
  if (!window.confirm(`Cancelar o treinamento de ${linha.clinica} em ${dataBr(linha.data)}?`)) return
  try {
    await api.homCancelarClinica(linha.id)
    await carregar()
  } catch (e) {
    falha.value = mensagemDe(e)
  }
}
</script>

<template>
  <FaixaAviso v-if="falha" tom="alerta" class="aviso">{{ falha }}</FaixaAviso>
  <div class="resumo">
    <input v-model="busca" type="search" placeholder="Buscar clínica, assunto ou quem realizou" aria-label="Buscar" />
    <span aria-live="polite"><b>{{ filtradas.length }}</b> resultado(s)</span>
  </div>
  <div class="h-cartao caixa">
    <p v-if="carregando" class="vazio">Carregando…</p>
    <p v-else-if="!filtradas.length" class="vazio">{{ linhas.length ? 'Nada encontrado.' : 'Nenhum treinamento de clínica registrado.' }}</p>
    <Tabela v-else :colunas="colunas" :linhas="filtradas">
      <template #clinica="{ linha }"><b>{{ linha.clinica }}</b></template>
      <template #assunto="{ linha }">{{ linha.assunto }}</template>
      <template #data="{ linha }"><span class="numero">{{ dataBr(linha.data) }}</span><template v-if="linha.horario"><br /><span class="fraco numero">{{ linha.horario }}</span></template></template>
      <template #instrutor="{ linha }">{{ linha.instrutor }}</template>
      <template #participantes="{ linha }">
        <b>{{ linha.participantes.length }}</b> · {{ linha.participantes.slice(0, 2).join(', ') }}
        <span v-if="linha.participantes.length > 2" class="mais" :title="linha.participantes.slice(2).join(', ')">+{{ linha.participantes.length - 2 }}</span>
      </template>
      <template #comprovante="{ linha }">
        <div class="arquivo">
          <a v-if="linha.comprovante" :href="api.urlHomClinica(linha.id)" :title="linha.comprovante" download>Comprovante</a>
          <Selo v-else tom="pendente">Sem comprovante</Selo>
          <button v-if="podeAnexar" type="button" :aria-expanded="anexando === linha.id" @click="anexando = anexando === linha.id ? null : linha.id">
            {{ anexando === linha.id ? 'Fechar' : linha.comprovante ? 'Trocar' : 'Anexar' }}
          </button>
          <ColarArquivo v-if="anexando === linha.id" :model-value="null" focar @update:model-value="(a) => anexar(linha, a)" />
        </div>
      </template>
      <template #acoes="{ linha }"><button type="button" class="h-botao pequeno" @click="cancelar(linha)">Cancelar</button></template>
    </Tabela>
  </div>
</template>

<style scoped>
.aviso { margin-bottom: 18px; }
.resumo { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin: 14px 0 10px; }
.resumo input { width: 320px; max-width: 100%; }
.caixa { padding: 0; overflow: hidden; }
.arquivo { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px; }
.arquivo a { font-weight: 700; }
.arquivo button { background: none; border: 0; padding: 0; font: inherit; font-weight: 700; color: var(--destaque); text-decoration: underline; cursor: pointer; }
.mais { font-size: 12px; font-weight: 700; padding: 1px 7px; margin-left: 4px; border-radius: 99px; background: var(--superficie-2); color: var(--texto-2); }
.vazio { margin: 0; padding: 40px 20px; text-align: center; color: var(--texto-fraco); }
</style>
