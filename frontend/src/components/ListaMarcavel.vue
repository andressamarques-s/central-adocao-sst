<script setup>
// Lista de caixas com busca. Nada marcado = "Todos" (o filtro não restringe).
import { computed, ref } from 'vue'

const props = defineProps({ rotulo: String, opcoes: { type: Array, default: () => [] }, modelValue: { type: Array, default: () => [] },
  placeholder: { type: String, default: 'Buscar' }, todos: { type: String, default: 'Todos' } })
const emit = defineEmits(['update:modelValue'])

const busca = ref('')
const limpar = (t) => (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
const MAXIMO = 150
const filtradas = computed(() => {
  const termo = limpar(busca.value)
  return props.opcoes.filter((o) => !termo || limpar(o.rotulo).includes(termo))
})
const visiveis = computed(() => filtradas.value.slice(0, MAXIMO))

function alternar(valor) {
  const marcados = new Set(props.modelValue)
  marcados.has(valor) ? marcados.delete(valor) : marcados.add(valor)
  emit('update:modelValue', [...marcados])
}
</script>

<template>
  <div class="lista-marcavel">
    <span class="rotulo">{{ rotulo }}</span>
    <input v-model="busca" type="search" :placeholder="placeholder" :aria-label="`${placeholder}: ${rotulo}`" />
    <div class="caixas" role="group" :aria-label="rotulo">
      <label><input type="checkbox" :checked="!modelValue.length" @change="emit('update:modelValue', [])" /> {{ todos }}</label>
      <label v-for="o in visiveis" :key="o.valor">
        <input type="checkbox" :checked="modelValue.includes(o.valor)" @change="alternar(o.valor)" /> {{ o.rotulo }}
      </label>
      <p v-if="filtradas.length > MAXIMO" class="fraco">Mostrando {{ MAXIMO }} de {{ filtradas.length }}: use a busca.</p>
      <p v-if="!filtradas.length" class="fraco">Nada encontrado.</p>
    </div>
  </div>
</template>

<style scoped>
.lista-marcavel { display: flex; flex-direction: column; gap: 4px; }
.rotulo { font-weight: 600; font-size: 13px; }
.caixas { border: 1px solid var(--grade); border-radius: 8px; padding: 4px 10px; max-height: 150px; overflow-y: auto; }
.caixas label { display: flex; align-items: center; gap: 8px; min-height: 28px; font-size: 13px; cursor: pointer; }
.caixas p { margin: 4px 0; font-size: 12px; }
</style>