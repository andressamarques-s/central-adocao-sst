<script setup>
// Comprovante de uma chamada: baixar, retirar o que foi errado e anexar o que falta
import { ref } from 'vue'
import { api } from '../../api.js'
import { pode } from '../../sessao.js'
import { mensagemDe } from '../dados.js'
import ColarArquivo from './ColarArquivo.vue'
import Selo from './Selo.vue'

const props = defineProps({
  comprovantes: { type: Array, required: true }, // [{ id, nome }]
  registros: { type: Array, required: true }, // ids que o arquivo novo vai cobrir
  falta: { type: Boolean, default: false },
})
const emit = defineEmits(['mudou', 'erro'])
const enviando = ref(false)
const anexando = ref(false)
const podeAlterar = () => pode('registro_treinamento', 'inclusao')

// Colou ou escolheu: já envia
async function enviar(arquivo) {
  if (!arquivo || enviando.value) return
  enviando.value = true
  try {
    await api.homAnexarComprovante(arquivo, props.registros)
    anexando.value = false
    emit('erro', '')
    emit('mudou')
  } catch (e) {
    emit('erro', mensagemDe(e))
  } finally {
    enviando.value = false
  }
}

async function retirar(c) {
  if (!window.confirm(`Retirar o comprovante "${c.nome}"? Ele deixa de valer para todos os treinamentos ligados a ele.`)) return
  try {
    await api.homRetirarComprovante(c.id)
    emit('mudou')
  } catch (e) {
    emit('erro', mensagemDe(e))
  }
}
</script>

<template>
  <div class="comprovantes">
    <span v-for="c in comprovantes" :key="c.id" class="arquivo">
      <a :href="api.urlHomComprovante(c.id)" :title="c.nome" download>Comprovante</a>
      <button v-if="podeAlterar()" type="button" :aria-label="`Retirar o comprovante ${c.nome}`" title="Retirar" @click="retirar(c)">×</button>
    </span>
    <Selo v-if="falta" tom="pendente">Sem comprovante</Selo>
    <button v-if="falta && podeAlterar()" type="button" class="anexar" :aria-expanded="anexando" @click="anexando = !anexando">
      {{ anexando ? 'Fechar' : 'Anexar' }}
    </button>
    <div v-if="anexando && falta" class="onde" @keydown.esc="anexando = false">
      <p v-if="enviando" class="fraco">Enviando…</p>
      <ColarArquivo v-else :model-value="null" focar @update:model-value="enviar" />
    </div>
  </div>
</template>

<style scoped>
.comprovantes { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px; }
.arquivo { display: inline-flex; align-items: center; gap: 2px; }
.arquivo a { font-weight: 700; }
.arquivo button { background: none; border: 0; padding: 0 4px; font-size: 16px; line-height: 1; color: var(--destaque); cursor: pointer; }
.anexar { background: none; border: 0; padding: 0; font: inherit; font-weight: 700; color: var(--destaque); text-decoration: underline; cursor: pointer; }
.onde { width: 100%; }
</style>
