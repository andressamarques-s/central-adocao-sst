<script setup>
import FiltroTabela from './FiltroTabela.vue'
// Unidades × módulos com o ícone de situação (mesma leitura da tabela de empresas do painel).
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import SeloSituacao from './SeloSituacao.vue'
import { dataBr } from '../periodo.js'
import { SITUACOES } from '../situacao.js'

const props = defineProps({ dados: Object })
const route = useRoute()
const ordem = ref('vitalidade')
const soAtivas = ref(true)

const situacoesNaLegenda = computed(() =>
  Object.keys(SITUACOES).filter((s) => props.dados.unidades.some((u) => Object.values(u.modulos).some((m) => m.situacao === s))))

const colunas = computed(() => [
  { rotulo: 'Unidade', valor: (u) => [u.nome, u.codigo, u.cidade, u.uf] },
  { rotulo: 'Em uso', valor: (u) => u.vitalidade, tipo: 'num', semBusca: true },
  ...props.dados.modulos.map((m) => (
    { rotulo: m.titulo, valor: (u) => SITUACOES[u.modulos[m.chave].situacao]?.rotulo, lista: true, semBusca: true })),
])
const linhas = computed(() => {
  const lista = props.dados.unidades.filter((u) => !soAtivas.value || u.ativa)
  return [...lista].sort((a, b) =>
    ordem.value === 'nome' ? a.nome.localeCompare(b.nome, 'pt-BR')
      : b.vitalidade - a.vitalidade || b.amplitude - a.amplitude || a.nome.localeCompare(b.nome, 'pt-BR'))
})
const inativasComMovimento = computed(() => props.dados.unidades.filter((u) => !u.ativa).length)

function detalheCelula(m) {
  if (m.situacao === 'PENDENTE') return 'módulo ainda sem fonte de dados'
  if (m.situacao === 'SO EMPRESA') return 'o SOC só informa por empresa'
  if (!m.ultima) return 'nenhum registro'
  return `último em ${dataBr(m.ultima)} (${m.dias} dias) · ${m.qtd} no período`
}
</script>

<template>
  <div class="barra-tabela">
    <div class="legenda">
      <SeloSituacao v-for="s in situacoesNaLegenda" :key="s" :situacao="s" />
    </div>
    <div class="controles">
      <label v-if="inativasComMovimento" class="fraco caixa">
        <input v-model="soAtivas" type="checkbox" /> Só unidades ativas
      </label>
      <select v-model="ordem" aria-label="Ordenar">
        <option value="vitalidade">Mais módulos em uso</option>
        <option value="nome">Nome</option>
      </select>
    </div>
  </div>

  <FiltroTabela :linhas="linhas" :colunas="colunas" v-slot="{ linhas: visiveis }">
    <div class="tabela-rolagem">
      <table>
        <thead>
          <tr>
            <th>Unidade</th>
            <th class="num">Em uso</th>
            <th v-for="m in dados.modulos" :key="m.chave" class="mod"><span>{{ m.titulo }}</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="u in visiveis" :key="u.codigo">
            <td class="nome">
              <router-link :to="{ path: `/empresa/${dados.empresa.codigo}/unidade/${u.codigo}`, query: { inicio: route.query.inicio, fim: route.query.fim } }">{{ u.nome }}</router-link>
              <span class="fraco codigo">
                {{ u.codigo }}<template v-if="u.cidade"> · {{ u.cidade }}<template v-if="u.uf">/{{ u.uf }}</template></template><template v-if="!u.ativa"> · inativa</template>
              </span>
            </td>
            <td class="num numero">{{ u.vitalidade }}/{{ dados.total_modulos }}</td>
            <td v-for="m in dados.modulos" :key="m.chave" class="celula">
              <SeloSituacao compacto :situacao="u.modulos[m.chave].situacao" :detalhe="`${m.titulo}: ${detalheCelula(u.modulos[m.chave])}`" />
            </td>
          </tr>
          <tr v-if="!linhas.length"><td :colspan="dados.modulos.length + 2" class="fraco">Nenhuma unidade com esse filtro.</td></tr>
        </tbody>
      </table>
    </div>
  </FiltroTabela>
</template>

<style scoped>
.barra-tabela { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: center; margin-bottom: 12px; }
.controles { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.caixa { display: flex; gap: 6px; align-items: center; font-size: 13px; }
.caixa input { padding: 0; }
.legenda { display: flex; gap: 8px; flex-wrap: wrap; }
.tabela-rolagem { max-height: 70vh; }
th.mod { padding: 6px 2px; vertical-align: bottom; height: 130px; }
th.mod span { writing-mode: vertical-rl; transform: rotate(180deg); white-space: nowrap; display: inline-block; }
.num { text-align: right; white-space: nowrap; }
.celula { padding: 4px 2px; text-align: center; }
.nome { min-width: 220px; }
.nome a { display: block; color: var(--texto); font-weight: 500; }
.codigo { font-size: 12px; }
</style>
