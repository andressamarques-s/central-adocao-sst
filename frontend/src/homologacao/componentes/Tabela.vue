<script setup>
// Tabela simples: cada coluna é preenchida por um slot com o mesmo id
defineProps({
  colunas: { type: Array, required: true }, // [{ id, rotulo }]
  linhas: { type: Array, required: true },
})
</script>

<template>
  <div class="rolagem">
    <table class="tabela-azul">
      <thead><tr><th v-for="c in colunas" :key="c.id" scope="col">{{ c.rotulo }}</th></tr></thead>
      <tbody>
        <tr v-for="l in linhas" :key="l.id">
          <td v-for="c in colunas" :key="c.id"><slot :name="c.id" :linha="l" /></td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.rolagem { max-height: 70vh; overflow: auto; }
th, td { padding: 12px 14px; vertical-align: middle; }
table.tabela-azul th:first-child, table.tabela-azul th:last-child { border-radius: 0; }
tbody tr:last-child td { border-bottom: none; }
</style>
