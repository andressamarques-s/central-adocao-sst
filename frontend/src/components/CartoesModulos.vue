<script setup>
// Um cartão por módulo: situação, quantidade no período, último movimento e gráfico mês a mês.
// Usado no detalhe da empresa e no da unidade.
import { computed } from 'vue'
import GraficoMensal from './GraficoMensal.vue'
import SeloSituacao from './SeloSituacao.vue'
import { dataBr } from '../periodo.js'
import { SITUACOES } from '../situacao.js'

// `links`: {chave do módulo: rota} - o cartão vira link para a tela do módulo (ex.: Exames)
const props = defineProps({ modulos: Array, situacao: Object, meses: Array, links: { type: Object, default: () => ({}) } })

// Módulos em uso primeiro, depois os parados; "a mapear" e "só por empresa" por último.
// Módulo que não se aplica à empresa (ex.: vacinação numa sede administrativa) não aparece.
const cartoes = computed(() => props.modulos
  .filter((m) => props.situacao[m.chave] && props.situacao[m.chave].situacao !== 'NAO SE APLICA')
  .map((m) => ({ ...m, ...props.situacao[m.chave] }))
  .sort((a, b) => SITUACOES[a.situacao].ordem - SITUACOES[b.situacao].ordem))
</script>

<template>
  <section class="grade-modulos">
    <component :is="links[m.chave] ? 'router-link' : 'article'" v-for="m in cartoes" :key="m.chave" :to="links[m.chave]"
               class="cartao modulo" :class="{ apagado: m.qtd === null, clicavel: links[m.chave] }"
               :title="links[m.chave] ? `Abrir a tela de ${m.titulo}` : ''">
      <div class="topo-modulo">
        <h3>{{ m.titulo }}</h3>
        <SeloSituacao :situacao="m.situacao" />
      </div>
      <p v-if="m.situacao === 'PENDENTE'" class="fraco">Ainda sem fonte de dados no SOC. Não entra na conta dos módulos.</p>
      <p v-else-if="m.situacao === 'SO EMPRESA'" class="fraco">O SOC só informa este módulo por empresa, sem a unidade.</p>
      <template v-else>
        <p class="resumo">
          <span class="grande numero">{{ m.qtd.toLocaleString('pt-BR') }}</span>
          <span class="fraco">{{ m.indicador.toLowerCase() }} no período</span>
        </p>
        <p class="fraco ultimo">
          <template v-if="m.ultima">Último em {{ dataBr(m.ultima) }} ({{ m.dias }} {{ m.dias === 1 ? 'dia' : 'dias' }} atrás)</template>
          <template v-else>Nenhum registro até agora</template>
        </p>
        <GraficoMensal v-if="m.qtd" :meses="meses" :valores="m.por_mes" :indicador="m.indicador" />
        <span v-if="links[m.chave]" class="abrir">Ver detalhes de {{ m.titulo.toLowerCase() }} →</span>
      </template>
    </component>
  </section>
</template>

<style scoped>
.grade-modulos { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 12px; }
.modulo { display: flex; flex-direction: column; gap: 4px; }
.apagado { opacity: 0.7; }
.clicavel { color: inherit; cursor: pointer; transition: border-color .15s; }
.clicavel:hover { border-color: var(--apoio); text-decoration: none; }
.abrir { font-size: 13px; font-weight: 700; color: var(--destaque); margin-top: 4px; }
.topo-modulo { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.resumo { margin: 6px 0 0; display: flex; align-items: baseline; gap: 8px; }
.grande { font-size: 24px; font-weight: 600; }
.ultimo { margin: 0 0 4px; font-size: 13px; }
p { margin: 0; }
</style>
