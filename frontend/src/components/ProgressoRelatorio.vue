<script setup>
// Aviso de processamento de relatório demorado: cronômetro e barra em movimento enquanto o servidor monta o arquivo.
// Não é uma porcentagem real: o servidor só responde quando termina.
import { onBeforeUnmount, ref, watch } from 'vue'

const props = defineProps({ ativo: { type: Boolean, default: false }, texto: { type: String, default: 'Gerando o relatório…' } })
const segundos = ref(0)
let relogio = null

watch(() => props.ativo, (ligado) => {
  clearInterval(relogio)
  segundos.value = 0
  if (ligado) relogio = setInterval(() => { segundos.value += 1 }, 1000)
}, { immediate: true })
onBeforeUnmount(() => clearInterval(relogio))

const tempo = () => `${String(Math.floor(segundos.value / 60)).padStart(2, '0')}:${String(segundos.value % 60).padStart(2, '0')}`
</script>

<template>
  <div v-if="ativo" class="progresso" role="status" aria-live="polite">
    <div class="linha"><span>{{ texto }}</span><b class="tempo">{{ tempo() }}</b></div>
    <div class="trilho"><div class="barra"></div></div>
    <span class="fraco">Pode demorar alguns minutos quando busca os CPFs no SOC empresa a empresa. Não feche esta página.</span>
  </div>
</template>

<style scoped>
.progresso { display: flex; flex-direction: column; gap: 6px; margin: 12px 0; padding: 10px 14px; border-radius: 10px; background: var(--superficie-2); font-size: 13px; }
.linha { display: flex; justify-content: space-between; gap: 12px; }
.tempo { font-variant-numeric: tabular-nums; color: var(--destaque); }
.trilho { height: 6px; border-radius: 99px; background: rgba(0, 85, 140, 0.15); overflow: hidden; }
.barra { height: 100%; width: 35%; border-radius: 99px; background: var(--marca); animation: correr 1.4s ease-in-out infinite; }
@keyframes correr { 0% { transform: translateX(-100%); } 100% { transform: translateX(300%); } }
@media (prefers-reduced-motion: reduce) { .barra { animation: none; width: 100%; opacity: 0.5; } }
</style>
