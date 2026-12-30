<script setup>
// Exames que vencem de hoje até 7 dias: nome · unidade · exame · data (sem CPF).
import { dataBr } from '../periodo.js'

defineProps({ alerta: Object, link: Object, textoLink: String })

function quando(dias) {
  if (dias === 0) return 'hoje'
  if (dias === 1) return 'amanhã'
  return `em ${dias} dias`
}
</script>

<template>
  <section class="alerta" aria-label="Exames a vencer nesta semana">
    <div class="cab">
      <span class="selo">ALERTA</span>
      <h2>A vencer nesta semana</h2>
    </div>
    <p v-if="alerta.total" class="resumo">
      {{ alerta.total }} {{ alerta.total === 1 ? 'exame vence' : 'exames vencem' }} até {{ dataBr(alerta.ate) }}<template v-if="alerta.total > alerta.itens.length">. Os {{ alerta.itens.length }} mais próximos:</template>
    </p>
    <p v-else class="resumo vazio">Nenhum exame vence nos próximos 7 dias.</p>
    <ol v-if="alerta.itens.length">
      <li v-for="(item, i) in alerta.itens" :key="i">
        <span class="n">{{ i + 1 }}</span>
        <div class="quem">
          <b>{{ item.funcionario || 'Funcionário sem nome' }}</b>
          <span>{{ item.unidade }} · {{ item.exame }}</span>
        </div>
        <div class="data"><b>{{ dataBr(item.refazer).slice(0, 5) }}</b>{{ quando(item.dias) }}</div>
      </li>
    </ol>
    <router-link v-if="link && alerta.total" :to="link" class="mais">{{ textoLink }}</router-link>
  </section>
</template>

<style scoped>
.alerta { border: 1px solid var(--borda-f1b8b8); background: var(--fundo-fff7f7); border-radius: 12px; overflow: hidden; }
.cab { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 12px 16px 4px; flex-wrap: wrap; }
.selo { background: var(--st-ocioso); color: #fff; font-size: 11px; font-weight: 800; letter-spacing: .06em; padding: 3px 9px; border-radius: 6px; }
h2 { color: var(--texto-8f2424); font-size: 16px; }
.resumo { padding: 0 16px 8px; color: var(--texto-2); font-size: 13px; margin: 0; }
.resumo.vazio { padding-bottom: 14px; }
ol { list-style: none; margin: 0; padding: 0 8px 8px; display: flex; flex-direction: column; gap: 4px; }
li { display: grid; grid-template-columns: 26px minmax(0, 1fr) auto; gap: 10px; align-items: center; background: var(--superficie);
  border: 1px solid var(--borda-f6d3d3); border-radius: 8px; padding: 8px 10px; }
.n { width: 22px; height: 22px; border-radius: 50%; background: var(--fundo-fbe7e7); color: var(--st-ocioso); font-size: 12px; font-weight: 700; display: grid; place-items: center; }
.quem { min-width: 0; }
.quem b { display: block; font-size: 13px; }
.quem span { display: block; font-size: 12px; color: var(--texto-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.data { text-align: right; font-size: 12px; white-space: nowrap; color: var(--texto-2); }
.data b { display: block; color: var(--st-ocioso); font-size: 13px; }
.mais { display: block; text-align: center; font-size: 13px; font-weight: 700; padding: 9px; border-top: 1px solid var(--borda-f6d3d3); background: var(--superficie); }
</style>
