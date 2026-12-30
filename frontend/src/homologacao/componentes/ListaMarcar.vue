<script setup>
// Lista com caixas para marcar vários itens, com os atalhos de marcar tudo e limpar
defineProps({
  titulo: { type: String, required: true },
  itens: { type: Array, required: true }, // [{ valor, rotulo }]
  todos: { type: String, default: 'Marcar todos' },
  vazio: { type: String, default: '' },
  erro: { type: String, default: '' },
})
const marcados = defineModel({ type: Array, required: true })
</script>

<template>
  <fieldset class="lista-marcar">
    <legend>{{ titulo }}
      <button v-if="itens.length" type="button" @click="marcados = itens.map((i) => i.valor)">{{ todos }}</button>
      <button v-if="marcados.length" type="button" @click="marcados = []">Limpar</button>
    </legend>
    <p v-if="!itens.length" class="fraco">{{ vazio }}</p>
    <div v-else class="itens">
      <label v-for="i in itens" :key="i.valor"><input v-model="marcados" type="checkbox" :value="i.valor" />{{ i.rotulo }}</label>
    </div>
    <p v-if="erro" class="h-erro-campo">{{ erro }}</p>
  </fieldset>
</template>

<style scoped>
.lista-marcar { border: 1px solid var(--borda); border-radius: 10px; padding: 6px 12px 10px; margin: 0; min-width: 0; }
.lista-marcar legend { font-size: 13px; font-weight: 700; padding: 0 6px; }
.lista-marcar legend button { margin-left: 10px; background: none; border: 0; padding: 0; color: var(--destaque); font-weight: 700; cursor: pointer; }
.itens { display: flex; flex-direction: column; gap: 7px; max-height: 200px; overflow-y: auto; padding: 2px; }
.itens label { display: flex; align-items: center; gap: 8px; font-size: 13px; }
.itens input { width: 16px; height: 16px; min-height: 0; flex: none; margin: 0; }
</style>
