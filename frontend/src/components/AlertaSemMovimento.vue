<script setup>
// Empresas sem nenhum módulo em uso: nada movimentado nos últimos `alerta.dias` dias (régua da Adoção).
import { computed, ref } from 'vue'
import { dataBr } from '../periodo.js'

const props = defineProps({ alerta: Object })
const MOSTRAR = 8
const todas = ref(false)
const itens = computed(() => (todas.value ? props.alerta.itens : props.alerta.itens.slice(0, MOSTRAR)))

function quando(item) {
  if (!item.ultima) return 'nunca movimentou'
  return `último em ${dataBr(item.ultima)} (${item.dias} dias)`
}
</script>

<template>
  <section class="alerta" aria-label="Empresas sem movimentação">
    <div class="cab">
      <span class="selo">ATENÇÃO</span>
      <h2>Empresas sem movimentação</h2>
    </div>
    <p v-if="alerta.total" class="resumo">
      {{ alerta.total }} {{ alerta.total === 1 ? 'empresa cadastrada não movimentou' : 'empresas cadastradas não movimentaram' }}
      nenhum módulo do SOC nos últimos {{ alerta.dias }} dias<template v-if="alerta.nunca">
      ({{ alerta.nunca }} {{ alerta.nunca === 1 ? 'nunca movimentou' : 'nunca movimentaram' }})</template>.
    </p>
    <p v-else class="resumo vazio">Todas as empresas movimentaram algum módulo nos últimos {{ alerta.dias }} dias.</p>
    <ol v-if="alerta.itens.length">
      <li v-for="e in itens" :key="e.codigo">
        <router-link :to="`/empresa/${e.codigo}`" class="nome">{{ e.nome }}</router-link>
        <span class="quando" :class="{ nunca: !e.ultima }">{{ quando(e) }}</span>
      </li>
    </ol>
    <button v-if="alerta.itens.length > MOSTRAR" type="button" class="mais" @click="todas = !todas">
      {{ todas ? 'Mostrar menos' : `Ver todas (${alerta.itens.length})` }}</button>
  </section>
</template>

<style scoped>
.alerta { border: 1px solid var(--borda-f0d58a); background: var(--fundo-fffaeb); border-radius: 12px; overflow: hidden; }
.cab { display: flex; align-items: center; gap: 10px; padding: 12px 16px 4px; flex-wrap: wrap; }
.selo { background: #b07800; color: #fff; font-size: 11px; font-weight: 800; letter-spacing: .06em; padding: 3px 9px; border-radius: 6px; }
h2 { color: var(--texto-7a5200); font-size: 16px; }
.resumo { padding: 0 16px 8px; color: var(--texto-2); font-size: 13px; margin: 0; }
.resumo.vazio { padding-bottom: 14px; }
ol { list-style: none; margin: 0; padding: 0 8px 8px; display: flex; flex-direction: column; gap: 4px; }
li { display: flex; flex-direction: column; background: var(--superficie); border: 1px solid var(--borda-f3e2b0); border-radius: 8px; padding: 7px 10px; min-width: 0; }
.nome { font-size: 13px; font-weight: 700; color: var(--texto); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.quando { font-size: 12px; color: var(--texto-2); }
.quando.nunca { color: var(--texto-8a5c00); font-weight: 600; }
.mais { display: block; width: 100%; text-align: center; font-size: 13px; font-weight: 700; padding: 9px; border: none; border-top: 1px solid var(--borda-f3e2b0);
  border-radius: 0; background: var(--superficie); color: var(--destaque); cursor: pointer; }
</style>
