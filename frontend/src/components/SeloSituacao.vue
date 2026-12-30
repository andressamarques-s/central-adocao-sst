<script setup>
import { computed } from 'vue'
import { SITUACOES } from '../situacao.js'

const props = defineProps({ situacao: String, compacto: Boolean, detalhe: String })
const s = computed(() => SITUACOES[props.situacao] || SITUACOES['SEM MOVIMENTO'])
const titulo = computed(() => s.value.rotulo + (props.detalhe ? ' — ' + props.detalhe : ''))
</script>

<template>
  <span class="selo" :class="{ compacto }" :style="{ '--cor': `var(${s.cor})` }" :title="titulo" :aria-label="titulo">
    <span class="icone" aria-hidden="true">{{ s.icone }}</span>
    <span v-if="!compacto">{{ s.rotulo }}</span>
  </span>
</template>

<style scoped>
.selo {
  display: inline-flex; align-items: center; gap: 6px; white-space: nowrap;
  font-size: 12px; font-weight: 600; color: var(--texto-2);
  padding: 2px 8px 2px 6px; border-radius: 999px; background: var(--superficie-2);
}
.icone { color: var(--cor); font-size: 11px; line-height: 1; }
.compacto { padding: 0; width: 26px; height: 22px; justify-content: center; border-radius: 6px;
  background: color-mix(in srgb, var(--cor) 18%, transparent); }
.compacto .icone { font-size: 12px; }
</style>
