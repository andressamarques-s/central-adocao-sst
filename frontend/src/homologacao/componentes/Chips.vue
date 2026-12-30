<script setup>
// Lista de chips com botão de remover (participantes e anexos)
import Icone from './Icone.vue'

defineProps({ itens: { type: Array, required: true }, removivel: { type: Boolean, default: true } })
defineEmits(['remover'])
</script>

<template>
  <ul v-if="itens.length" class="chips">
    <li v-for="(item, i) in itens" :key="item">
      {{ item }}
      <button v-if="removivel" type="button" :aria-label="`Remover ${item}`" @click="$emit('remover', i)"><Icone nome="fechar" :tamanho="12" /></button>
    </li>
  </ul>
</template>

<style scoped>
.chips { display: flex; flex-wrap: wrap; gap: 8px; list-style: none; margin: 0; padding: 0; }
li { display: inline-flex; align-items: center; gap: 6px; padding: 5px 12px; border-radius: 99px; font-size: 13px; font-weight: 600; overflow-wrap: anywhere;
  background: var(--apoio-fundo); color: var(--destaque); border: 1px solid var(--borda-c9dbeb); }
button { display: grid; place-items: center; background: none; border: none; padding: 2px; margin-right: -4px; color: inherit; border-radius: 50%; }
button:hover { background: var(--borda-c9dbeb); }
</style>
