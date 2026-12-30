<script setup>
// Barra do topo: onde a pessoa está, o sino, a pesquisa e o menu dela
import MenuUsuario from './MenuUsuario.vue'
import Pesquisa from './Pesquisa.vue'
import Sino from './Sino.vue'

defineProps({ caminho: { type: Array, default: () => [] }, telas: { type: Array, default: () => [] } })
</script>

<template>
  <header class="barra">
    <nav v-if="caminho.length" class="caminho" aria-label="Você está em">
      <template v-for="(parte, i) in caminho" :key="parte">
        <span v-if="i" class="separador" aria-hidden="true">/</span>
        <b v-if="i === caminho.length - 1">{{ parte }}</b>
        <span v-else>{{ parte }}</span>
      </template>
    </nav>
    <div class="direita">
      <Sino />
      <Pesquisa :telas="telas" />
      <MenuUsuario />
    </div>
  </header>
</template>

<style scoped>
.barra { position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; min-height: 60px; padding: 8px 28px;
  border-bottom: 1px solid var(--borda); background: var(--superficie); }
.caminho { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; color: var(--texto-2); }
.caminho b { color: var(--texto); }
.separador { color: var(--eixo); }
.direita { display: flex; align-items: center; justify-content: flex-end; gap: 12px; margin-left: auto; }
@media (max-width: 860px) {
  .barra { padding: 8px 16px; }
  .direita { width: 100%; }
}
</style>
