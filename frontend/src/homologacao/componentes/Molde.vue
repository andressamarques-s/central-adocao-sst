<script setup>
// Moldura comum das três telas, no padrão das páginas da Central (o menu é o do próprio sistema)
import '../homologacao.css'

defineProps({ titulo: { type: String, required: true }, subtitulo: { type: String, required: true } })
</script>

<template>
  <main class="pagina proto">
    <slot name="aviso" />
    <h1>{{ titulo }}</h1>
    <p class="subtitulo">{{ subtitulo }}</p>
    <slot />
  </main>
</template>
