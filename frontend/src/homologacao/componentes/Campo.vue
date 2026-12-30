<script setup>
// Rótulo visível acima do campo e erro abaixo. O campo recebe v-bind="atributos".
import { useId } from 'vue'

defineProps({ rotulo: { type: String, required: true }, erro: { type: String, default: '' } })
const id = useId()
</script>

<template>
  <div class="campo">
    <label :for="id">{{ rotulo }}</label>
    <slot :atributos="{ id, 'aria-invalid': erro ? 'true' : undefined, 'aria-describedby': erro ? `${id}-erro` : undefined }" />
    <p v-if="erro" :id="`${id}-erro`" class="h-erro-campo">{{ erro }}</p>
  </div>
</template>

<style scoped>
.campo { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
label { font-size: 13px; font-weight: 600; color: var(--texto-2); }
</style>
