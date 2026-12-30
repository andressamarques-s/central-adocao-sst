<script setup>
// Faixa no topo enquanto há manutenção avisada: aparece desde o envio e some sozinha no horário do fim
import { avisos, quando } from '../avisos.js'
</script>

<template>
  <div v-if="avisos.manutencao.length" class="faixa-manutencao" role="status">
    <p v-for="m in avisos.manutencao" :key="m.id">
      <b>▲ Manutenção: {{ m.titulo }}</b>
      <span>De {{ quando(m.inicio) }} até {{ quando(m.fim) }}.</span>
      <span v-if="m.texto">{{ m.texto }}</span>
    </p>
  </div>
</template>

<style scoped>
.faixa-manutencao { padding: 10px 20px; font-size: 13px; background: var(--fundo-fff4d6); color: var(--texto-8a5c00); border-bottom: 1px solid var(--borda-f0d58a); }
.faixa-manutencao p { display: flex; flex-wrap: wrap; gap: 4px 10px; margin: 0; white-space: pre-line; }
.faixa-manutencao p + p { margin-top: 4px; }
</style>
