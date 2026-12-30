<script setup>
// Badge: sempre com texto. ok = verde, pendente = âmbar, info = azul claro, revisao = roxo.
defineProps({ tom: { type: String, default: 'info' }, grande: { type: Boolean, default: false } })
</script>

<template>
  <span class="selo" :class="[tom, { grande }]"><slot /></span>
</template>

<style scoped>
.selo { display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px; border-radius: 99px; font-size: 12px; font-weight: 700; white-space: nowrap; }
.grande { padding: 9px 20px; font-size: 16px; }
.ok { background: var(--fundo-e5f5e5); color: var(--texto-087a08); }
.pendente { background: var(--fundo-fff4d6); color: var(--texto-8a5c00); }
.ocioso { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); }
.info { background: var(--apoio-fundo); color: var(--destaque); }
.revisao { background: var(--calc-fundo); color: var(--calc); }
</style>
