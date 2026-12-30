<script setup>
// Faixa de aviso: sucesso (verde) ou alerta (amarelo)
import Icone from './Icone.vue'

defineProps({ tom: { type: String, default: 'sucesso' }, fechavel: { type: Boolean, default: false } })
defineEmits(['fechar'])
</script>

<template>
  <div class="faixa" :class="tom" :role="tom === 'alerta' ? 'alert' : 'status'">
    <Icone :nome="tom === 'alerta' ? 'alerta' : 'ok'" />
    <div class="texto"><slot /></div>
    <button v-if="fechavel" type="button" aria-label="Fechar aviso" @click="$emit('fechar')"><Icone nome="fechar" :tamanho="14" /></button>
  </div>
</template>

<style scoped>
.faixa { display: flex; align-items: center; gap: 10px; padding: 12px 16px; border-radius: 12px; border: 1px solid; font-weight: 600; }
.texto { flex: 1; }
.sucesso { background: var(--fundo-eaf7ea); border-color: var(--borda-b9e3c3); color: var(--texto-0a6b2d); }
.alerta { background: var(--fundo-fff8e6); border-color: var(--borda-f0d58a); color: var(--texto-8a5c00); }
button { display: grid; place-items: center; background: none; border: none; color: inherit; padding: 4px; }
</style>
