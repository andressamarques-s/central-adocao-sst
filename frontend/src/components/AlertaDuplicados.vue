<script setup>
import FiltroTabela from './FiltroTabela.vue'
// Possíveis cadastros duplicados (mesmo nome e nascimento na mesma empresa). Usado na Convocação e em Vidas ativas.
import { computed, ref } from 'vue'
import { api } from '../api.js'
import { dataBr } from '../periodo.js'

const props = defineProps({ grupos: Array, podeDescartar: Boolean, mostrarEmpresa: Boolean, mostrarConvocacao: { type: Boolean, default: true } })
const emit = defineEmits(['descartado'])
const limite = ref(30)
const erro = ref('')
const descartando = ref('')

const colunas = computed(() => [
  { rotulo: 'Funcionário', valor: (g) => [g.nome, ...(props.mostrarEmpresa ? [g.empresa] : [])] },
  { rotulo: 'Cadastros', titulo: 'Cadastros (código · unidade · cargo · admissão)', valor: (g) => g.cadastros.flatMap((c) => [c.codigo, c.unidade, c.cargo]) },
  ...(props.mostrarConvocacao ? [{ rotulo: 'Convocações', valor: (g) => g.cadastros.reduce((s, c) => s + (c.convocacoes || 0), 0), tipo: 'num', semBusca: true }] : []),
])

async function descartar(g) {
  descartando.value = g.chave + g.codigos
  erro.value = ''
  try {
    await api.descartarDuplicidade({ empresa: g.empresa_codigo, chave: g.chave, codigos: g.codigos })
    emit('descartado', g)
  } catch (e) {
    erro.value = e.message
  } finally {
    descartando.value = ''
  }
}
</script>

<template>
  <section class="cartao alerta-dup">
    <div class="cab">
      <div>
        <h2>Possíveis cadastros duplicados</h2>
        <p class="numero">{{ grupos.length.toLocaleString('pt-BR') }}</p>
        <p class="fraco">pessoas com dois ou mais cadastros ativos na mesma empresa (mesmo nome e mesma data de nascimento).</p>
      </div>
    </div>
    <p class="explica">
      <b>O que significa:</b> possivelmente a mesma pessoa foi cadastrada duas vezes<template v-if="mostrarConvocacao">. <b>Cada cadastro gera a sua própria
      convocação</b>, e o exame pode ser cobrado em dobro</template>. Confira no SOC e inative o cadastro que sobrou.
      <template v-if="podeDescartar">Se forem pessoas diferentes (homônimos), clique em "Não é duplicidade" e o grupo não aparece mais.</template>
    </p>
    <details>
      <summary>Ver a lista</summary>
      <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
      <FiltroTabela :linhas="grupos" :colunas="colunas" v-slot="{ linhas: visiveis }">
        <div class="tabela-rolagem">
          <table>
            <thead><tr><th>Funcionário</th><th>Cadastros (código · unidade · cargo · admissão)</th><th v-if="mostrarConvocacao" class="num">Convocações</th><th v-if="podeDescartar"></th></tr></thead>
            <tbody>
              <tr v-for="g in visiveis.slice(0, limite)" :key="g.empresa_codigo + g.chave">
                <td><b>{{ g.nome }}</b><span class="fraco detalhe">nasc. {{ g.nascimento }}<template v-if="mostrarEmpresa"> · {{ g.empresa }}</template></span></td>
                <td><div v-for="c in g.cadastros" :key="c.codigo">{{ c.codigo }} · {{ c.unidade }} · {{ c.cargo }} · {{ dataBr(c.admissao) }}<span v-if="c.situacao !== 'Ativo'" class="fraco"> ({{ c.situacao }})</span></div></td>
                <td v-if="mostrarConvocacao" class="num numero">{{ g.cadastros.map((c) => c.convocacoes).join(' + ') }}</td>
                <td v-if="podeDescartar"><button type="button" class="fantasma" :disabled="descartando === g.chave + g.codigos" @click="descartar(g)">Não é duplicidade</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <button v-if="visiveis.length > limite" type="button" class="secundario mais" @click="limite += 30">Mostrar mais</button>
      </FiltroTabela>
    </details>
  </section>
</template>

<style scoped>
.alerta-dup { border: 1.5px solid var(--borda-cbb5ef); background: var(--fundo-faf7ff); display: flex; flex-direction: column; gap: 6px; }
h2 { font-size: 16px; }
.numero { font-size: 28px; font-weight: 800; line-height: 1.1; margin: 4px 0 0; }
p { margin: 0; }
.explica { background: var(--superficie); border-radius: 10px; padding: 9px 12px; font-size: 13px; color: var(--texto-2); }
.explica b { color: var(--texto); }
summary { cursor: pointer; font-weight: 700; color: var(--destaque); padding: 4px 0; }
.tabela-rolagem { max-height: 60vh; }
.detalhe { display: block; font-size: 12px; }
.num { text-align: right; }
td button { padding: 2px 9px; font-size: 12px; white-space: nowrap; }
.mais { margin-top: 8px; }
</style>
