<script setup>
import { computed } from 'vue'
import { hojeIso, PRESETS } from '../periodo.js'

// `presets`: as opções prontas (padrão: as do passado, de periodo.js)
const props = defineProps({ inicio: String, fim: String, presets: { type: Array, default: () => PRESETS } })
const emit = defineEmits(['mudar'])

const presetAtual = computed(() => {
  const h = hojeIso()
  const p = props.presets.find((p) => { const r = p.calcular(h); return r.inicio === props.inicio && r.fim === props.fim })
  return p ? p.id : 'personalizado'
})

function escolher(id) {
  const p = props.presets.find((p) => p.id === id)
  if (p) emit('mudar', p.calcular(hojeIso()))
}
</script>

<template>
  <div class="filtro" role="group" aria-label="Período">
    <label>
      <span class="fraco">Período</span>
      <select :value="presetAtual" @change="escolher($event.target.value)">
        <option v-for="p in presets" :key="p.id" :value="p.id">{{ p.rotulo }}</option>
        <option value="personalizado" disabled>Personalizado</option>
      </select>
    </label>
    <label>
      <span class="fraco">De</span>
      <input type="date" :value="inicio" :max="fim" @change="emit('mudar', { inicio: $event.target.value, fim })" />
    </label>
    <label>
      <span class="fraco">até</span>
      <input type="date" :value="fim" :min="inicio" @change="emit('mudar', { inicio, fim: $event.target.value })" />
    </label>
  </div>
</template>

<style scoped>
.filtro { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
label { display: flex; align-items: center; gap: 6px; font-size: 13px; }
</style>
