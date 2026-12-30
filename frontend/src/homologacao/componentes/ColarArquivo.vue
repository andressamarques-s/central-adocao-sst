<script setup>
// Comprovante: cola o print (Ctrl+V), sem precisar salvar em pasta; escolher um arquivo continua valendo para o PDF
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { hojeIso } from '../../periodo.js'
import { erroDoComprovante, TIPOS_DE_COMPROVANTE } from '../dados.js'

const props = defineProps({
  naPagina: { type: Boolean, default: false }, // aceita o Ctrl+V em qualquer lugar da tela, não só com o campo selecionado
  focar: { type: Boolean, default: false },
})
const arquivo = defineModel({ type: [File, Object], default: null })
const caixa = ref(null)
const erro = ref('')

function receber(novo) {
  erro.value = erroDoComprovante(novo)
  if (!erro.value) arquivo.value = novo
}

function colar(evento) {
  const dados = evento.clipboardData
  const colado = [...(dados?.items ?? [])].find((i) => i.kind === 'file')?.getAsFile()
  // Digitando num campo, um texto copiado (que às vezes traz junto uma imagem) continua sendo texto
  const digitando = evento.target.matches?.('input, textarea') && dados?.types.includes('text/plain')
  if (!colado || digitando) return
  evento.preventDefault()
  // O print chega sempre como "image.png": ganha um nome com a data
  const extensao = { 'image/png': 'png', 'image/jpeg': 'jpg' }[colado.type]
  receber(colado.name === 'image.png' && extensao ? new File([colado], `print-${hojeIso()}.${extensao}`, { type: colado.type }) : colado)
}

function escolher(evento) {
  const escolhido = evento.target.files[0]
  evento.target.value = ''
  if (escolhido) receber(escolhido)
}

// Miniatura, para conferir se é o print certo antes de salvar
const miniatura = ref('')
watch(arquivo, (novo) => {
  if (miniatura.value) URL.revokeObjectURL(miniatura.value)
  miniatura.value = novo?.type.startsWith('image/') ? URL.createObjectURL(novo) : ''
  if (novo) erro.value = ''
}, { immediate: true })
const tamanho = computed(() => (arquivo.value ? `${Math.max(1, Math.round(arquivo.value.size / 1024)).toLocaleString('pt-BR')} KB` : ''))

onMounted(() => {
  if (props.naPagina) document.addEventListener('paste', colar)
  if (props.focar) caixa.value.focus()
})
onBeforeUnmount(() => {
  document.removeEventListener('paste', colar)
  if (miniatura.value) URL.revokeObjectURL(miniatura.value)
})
</script>

<template>
  <div ref="caixa" class="colar" tabindex="0" role="group" aria-label="Comprovante: cole o print ou escolha um arquivo"
       @paste="!naPagina && colar($event)">
    <template v-if="arquivo">
      <img v-if="miniatura" :src="miniatura" alt="Print que será anexado" />
      <span class="nome"><b>{{ arquivo.name }}</b> <span class="fraco">{{ tamanho }}</span></span>
      <button type="button" class="tirar" @click="arquivo = null">Tirar</button>
    </template>
    <template v-else>
      <span>Cole o print aqui <kbd>Ctrl</kbd> + <kbd>V</kbd></span>
      <label class="escolher">ou escolha um arquivo<input type="file" :accept="TIPOS_DE_COMPROVANTE" @change="escolher" /></label>
    </template>
    <p v-if="erro" class="h-erro-campo" role="alert">{{ erro }}</p>
  </div>
</template>

<style scoped>
.colar { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 6px 14px; min-height: 64px; padding: 10px 14px;
  border: 1px dashed var(--eixo); border-radius: 10px; font-size: 13px; font-weight: 400; }
.colar:focus { outline: 2px solid var(--destaque); outline-offset: 0; border-style: solid; }
kbd { font: inherit; font-size: 11px; font-weight: 700; padding: 1px 6px; border: 1px solid var(--borda); border-radius: 5px; background: var(--superficie-2); }
.escolher { position: relative; font-weight: 700; color: var(--destaque); text-decoration: underline; cursor: pointer; }
.escolher input { position: absolute; inset: 0; opacity: 0; width: 100%; cursor: pointer; }
.escolher:focus-within { outline: 2px solid var(--destaque); }
img { max-width: 160px; max-height: 90px; border: 1px solid var(--borda); border-radius: 6px; }
.nome { overflow-wrap: anywhere; }
.tirar { background: none; border: 0; padding: 2px 4px; font-weight: 700; color: var(--destaque); cursor: pointer; }
.colar .h-erro-campo { width: 100%; text-align: center; }
</style>
