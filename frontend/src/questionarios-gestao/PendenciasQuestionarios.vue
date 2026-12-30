<script setup>
// Aba Pendências: seis situações que pedem ação. Processo concluído não é pendência.
import { computed, ref } from 'vue'
import { dataBr, hojeIso } from '../periodo.js'
import { CATEGORIAS_PENDENCIA, pendenciasDe, prazoVencido, PRIORIDADES } from './dados.js'

const props = defineProps({ linhas: { type: Array, required: true } })
defineEmits(['abrir'])

const escolhida = ref('')
const contar = (id) => props.linhas.filter((q) => pendenciasDe(q).some((c) => c.id === id)).length
const dias = (prazo) => Math.round((new Date(hojeIso()) - new Date(prazo)) / 86400000)

// P1 primeiro; dentro da prioridade, o prazo mais antigo (quem não tem prazo fica no fim)
const lista = computed(() => props.linhas
  .map((q) => ({ q, tipos: pendenciasDe(q) }))
  .filter((l) => (escolhida.value ? l.tipos.some((c) => c.id === escolhida.value) : l.tipos.length))
  .sort((a, b) => (a.q.prioridade || 'P9').localeCompare(b.q.prioridade || 'P9') || (a.q.prazo || '9999').localeCompare(b.q.prazo || '9999')))
</script>

<template>
  <div class="cartoes">
    <button v-for="c in CATEGORIAS_PENDENCIA" :key="c.id" type="button" class="cartao categoria" :class="{ marcada: escolhida === c.id }"
            :aria-pressed="escolhida === c.id" @click="escolhida = escolhida === c.id ? '' : c.id">
      <span class="total">{{ contar(c.id) }}</span>
      <span>{{ c.rotulo }}</span>
    </button>
  </div>

  <section class="cartao">
    <h2>{{ escolhida ? CATEGORIAS_PENDENCIA.find((c) => c.id === escolhida).rotulo : 'Todas as pendências' }} ({{ lista.length }})</h2>
    <p class="subtitulo">Clique em um cartão acima para ver só aquele tipo.</p>
    <p v-if="!lista.length" class="fraco">Nenhuma pendência com esses filtros.</p>
    <div v-else class="tabela-rolagem lista">
      <table class="tabela-azul">
        <thead><tr><th>Prioridade</th><th>Empresa e questionário</th><th>Pendências</th><th>Próxima ação</th><th>Prazo</th><th><span class="so-leitor">Detalhes</span></th></tr></thead>
        <tbody>
          <tr v-for="{ q, tipos } in lista" :key="`${q.empresaCodigo}|${q.codigo}`">
            <td><span class="prioridade" :class="q.prioridade">{{ PRIORIDADES[q.prioridade] || 'Sem prioridade' }}</span></td>
            <td><b>{{ q.empresa }}</b><br />{{ q.nome }} · {{ q.codigo }}</td>
            <td><span v-for="c in tipos" :key="c.id" class="etiqueta">{{ c.curto }}</span></td>
            <td>{{ q.proximaAcao || '—' }}</td>
            <td class="numero" :class="{ vencido: prazoVencido(q) }">
              {{ dataBr(q.prazo) }}<template v-if="prazoVencido(q)"><br />vencido há {{ dias(q.prazo) }} dia(s)</template>
            </td>
            <td><button type="button" class="detalhes" @click="$emit('abrir', q)">Detalhes</button></td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
.cartoes { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 12px; margin-bottom: 16px; }
.categoria { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; text-align: left; font-size: 13px; color: var(--texto-2); }
.categoria.marcada { border-color: var(--destaque); box-shadow: 0 0 0 1px var(--destaque); }
.total { font-size: 26px; font-weight: 700; color: var(--texto); }
td { font-size: 13px; }
.lista { max-height: 70vh; }
.prioridade, .etiqueta { display: inline-block; font-size: 12px; font-weight: 700; padding: 2px 9px; border-radius: 99px; }
.prioridade { white-space: nowrap; background: var(--superficie-2); color: var(--texto-2); }
.prioridade.P1 { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); }
.prioridade.P2 { background: var(--fundo-fff4d6); color: var(--texto-8a5c00); }
.etiqueta { margin: 0 4px 4px 0; font-weight: 600; background: var(--superficie-2); color: var(--texto-2); }
.vencido { color: var(--texto-a72b2b); font-weight: 700; }
.detalhes { padding: 3px 10px; font-size: 12px; }
.so-leitor { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
</style>
