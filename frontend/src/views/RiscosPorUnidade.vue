<script setup>
// Riscos por unidade: os cargos com pessoas e sem risco (afetam PCMSO e PGR); cargo vazio só quando pedido
import { computed, ref } from 'vue'
import { api, salvarArquivo } from '../api.js'
import Autocompletar from '../components/Autocompletar.vue'
import FiltroTabela from '../components/FiltroTabela.vue'

const linhas = ref([])
const lidoEm = ref(null)
const carregando = ref(true)
const falha = ref('')
const empresa = ref('')
const busca = ref('')
const mostrarTudo = ref(false)
const soSemGhe = ref(false)
const abertas = ref(new Set())

const semAcento = (t) => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
const chave = (l) => `${l.empresa_codigo}/${l.unidade_codigo}`
const num = (n) => n.toLocaleString('pt-BR')

api.riscos()
  .then((d) => { linhas.value = d.linhas; lidoEm.value = d.lido_em })
  .catch((e) => { falha.value = e.message })
  .finally(() => { carregando.value = false })

// O foco é o cargo com pessoas e sem risco. Cargo vazio e unidade em dia só aparecem com "Mostrar tudo".
// Não verificado (sem leitura, ou o que não coube na lista guardada) aparece sempre: nunca vale como vazio.
const pessoas = (c) => c.funcionarios ?? -1
const ajustadas = computed(() => linhas.value.map((l) => {
  const todos = [...l.sem_risco].sort((a, b) => pessoas(b) - pessoas(a))
  const comPessoas = todos.filter((c) => c.funcionarios > 0).length
  const vazios = todos.filter((c) => c.funcionarios === 0).length
  const faltam = l.cargos - l.com_risco
  return { ...l, faltam, comPessoas, vazios, naoVerificados: faltam - comPessoas - vazios, cortada: todos.length < faltam,
    sem_risco: mostrarTudo.value ? todos : todos.filter((c) => c.funcionarios !== 0) }
}).sort((a, b) => b.comPessoas - a.comPessoas || b.faltam - a.faltam))

const empresas = computed(() => [...new Map(linhas.value.map((l) => [l.empresa_codigo, l.empresa]))]
  .map(([valor, rotulo]) => ({ valor, rotulo })).sort((a, b) => a.rotulo.localeCompare(b.rotulo, 'pt-BR')))
const daEmpresa = computed(() => ajustadas.value.filter((l) => !empresa.value || l.empresa_codigo === empresa.value))
// A busca vale para instituição, unidade, setor e cargo
const filtradas = computed(() => {
  const termo = semAcento(busca.value.trim())
  // O cartão do GHE mostra as empresas sem GHE, com ou sem cargo a corrigir
  return daEmpresa.value.filter((l) => (soSemGhe.value ? l.usa_ghe && l.ghes === 0
    : mostrarTudo.value || l.comPessoas > 0 || l.naoVerificados > 0) && (!termo
    || [l.empresa, l.unidade, ...l.sem_risco.flatMap((c) => [c.setor, c.cargo])].some((v) => semAcento(v).includes(termo))))
})

// Cada cartão é um filtro da tabela
const cartaoAtivo = computed(() => (soSemGhe.value ? 'ghe' : mostrarTudo.value ? 'todas' : 'afetadas'))
function filtrar(cartao) {
  soSemGhe.value = cartao === 'ghe' && !soSemGhe.value
  if (cartao !== 'ghe') mostrarTudo.value = cartao === 'todas'
}

// GHE é da empresa toda: usa ou não, e quantos tem cadastrados
const textoGhe = (l) => (!l.usa_ghe ? 'Não usa' : l.ghes === null ? 'Usa · ainda não lido'
  : !l.ghes ? 'Usa · nenhum cadastrado' : `Usa · ${num(l.ghes)} cadastrado${l.ghes > 1 ? 's' : ''}`)
const classeGhe = (l) => (!l.usa_ghe || l.ghes === null ? 'neutro' : l.ghes ? 'bom' : 'ruim')

// Os cartões acompanham a instituição escolhida
const totais = computed(() => {
  const l = daEmpresa.value
  const soma = (f) => l.reduce((s, x) => s + f(x), 0)
  const usam = l.filter((x) => x.usa_ghe)
  const lidas = usam.filter((x) => x.ghes !== null)
  return {
    unidades: l.length, cargos: soma((x) => x.cargos), afetadas: l.filter((x) => x.comPessoas > 0).length,
    comPessoas: soma((x) => x.comPessoas), naoVerificados: soma((x) => x.naoVerificados),
    // Vazio enquanto ninguém que usa GHE foi lido
    semGhe: usam.length && !lidas.length ? null : new Set(lidas.filter((x) => !x.ghes).map((x) => x.empresa_codigo)).size,
  }
})
const quando = computed(() => (lidoEm.value ? new Date(lidoEm.value) : null))

// Funil em cada título; a planilha baixada leva o que está na tela
const COLUNAS = [
  { rotulo: 'Instituição / Unidade', valor: (l) => [l.empresa, l.unidade] },
  { rotulo: 'Cargos', tipo: 'num', valor: (l) => l.cargos },
  { rotulo: 'GHE', valor: textoGhe },
  { rotulo: 'Cargos com risco', tipo: 'num', valor: (l) => l.com_risco },
  { rotulo: 'Sem risco', tipo: 'num', valor: (l) => l.comPessoas }, // ordena e filtra pelos cargos com pessoas
]
const naTela = ref([])

function abrir(l) {
  if (!l.sem_risco.length) return
  const novas = new Set(abertas.value)
  if (!novas.delete(chave(l))) novas.add(chave(l))
  abertas.value = novas
}

// Excel montado no servidor: sempre os cargos com pessoas e sem risco das unidades que estão na tela
async function baixar() {
  try {
    salvarArquivo(await api.riscosPlanilha(naTela.value.map(chave)))
  } catch (e) {
    falha.value = e.message
  }
}
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>Riscos por unidade</h1>
        <p class="subtitulo">Segurança do Trabalho · Leitura diária do SOC.</p>
      </div>
    </div>

    <p v-if="falha" class="aviso">{{ falha }}</p>

    <div class="grade-kpi">
      <button type="button" class="cartao kpi" :aria-pressed="cartaoAtivo === 'todas'" @click="filtrar('todas')">
        <span class="rotulo">Unidades lidas</span><span class="valor">{{ num(totais.unidades) }}</span><span class="nota">com cargos ativos</span></button>
      <button type="button" class="cartao kpi falta" :aria-pressed="cartaoAtivo === 'ghe'" @click="filtrar('ghe')">
        <span class="rotulo">Empresas sem GHE cadastrado</span><span class="valor">{{ totais.semGhe === null ? '—' : num(totais.semGhe) }}</span>
        <span class="nota">{{ totais.semGhe === null ? 'na próxima leitura do SOC' : 'usam GHE, mas não têm nenhum' }}</span></button>
      <button type="button" class="cartao kpi falta" :aria-pressed="cartaoAtivo === 'afetadas'" @click="filtrar('afetadas')">
        <span class="rotulo">Cargos com pessoas e sem risco</span><span class="valor">{{ num(totais.comPessoas) }}</span>
        <span class="nota">para corrigir no SOC<template v-if="totais.naoVerificados"> · {{ num(totais.naoVerificados) }} ainda não verificados</template></span></button>
      <button type="button" class="cartao kpi falta" :aria-pressed="cartaoAtivo === 'afetadas'" @click="filtrar('afetadas')">
        <span class="rotulo">Unidades afetadas</span><span class="valor">{{ num(totais.afetadas) }}</span><span class="nota">com riscos pendentes</span></button>
      <div class="cartao kpi"><div class="rotulo">Última leitura</div><div class="valor">{{ quando ? quando.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' }) : '—' }}</div>
        <div class="nota">{{ quando ? quando.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }) : 'ainda não houve' }}</div></div>
    </div>

    <div class="filtros">
      <Autocompletar v-model="empresa" :opcoes="empresas" vazio="Todas as instituições" rotulo="Instituição" limpavel />
      <input v-model="busca" type="search" placeholder="Buscar unidade, setor ou cargo" aria-label="Buscar" />
      <label class="marcar"><input v-model="mostrarTudo" type="checkbox" /> Mostrar também cargos vazios e unidades em dia</label>
      <button type="button" class="baixar" :disabled="!naTela.some((l) => l.comPessoas)" @click="baixar">Baixar planilha</button>
    </div>

    <FiltroTabela :linhas="filtradas" :colunas="COLUNAS" :minimo="1" v-slot="{ linhas: visiveis }" @filtradas="(l) => (naTela = l)">
    <section class="cartao quadro">
      <p v-if="carregando" class="vazio">Carregando…</p>
      <p v-else-if="!filtradas.length" class="vazio">{{ linhas.length ? 'Nenhuma unidade neste filtro.' : 'Nenhuma leitura de riscos ainda.' }}</p>
      <div v-else class="tabela-rolagem alta">
        <table class="tabela-azul">
          <thead><tr><th>Instituição / Unidade</th><th class="num">Cargos</th><th>GHE</th><th>Cargos com risco</th><th>Sem risco</th></tr></thead>
          <tbody>
            <template v-for="l in visiveis" :key="chave(l)">
              <tr>
                <td>
                  <button type="button" class="abrir" :disabled="!l.sem_risco.length" :aria-expanded="abertas.has(chave(l))" @click="abrir(l)">
                    <span class="seta">{{ l.sem_risco.length ? (abertas.has(chave(l)) ? '▾' : '▸') : '' }}</span>
                    <span><b>{{ l.empresa }}</b><br /><span class="fraco">{{ l.unidade }}</span></span>
                  </button>
                </td>
                <td class="num numero">{{ num(l.cargos) }}</td>
                <td><span class="situacao" :class="classeGhe(l)">{{ textoGhe(l) }}</span></td>
                <td class="barra-celula"><span class="barra"><span :style="{ width: (l.cargos ? (l.com_risco / l.cargos) * 100 : 0) + '%' }"></span></span><b>{{ num(l.com_risco) }}</b> de {{ num(l.cargos) }}</td>
                <td>
                  <div class="situacoes">
                    <span v-if="l.comPessoas" class="situacao ruim">{{ num(l.comPessoas) }} com pessoas</span>
                    <span v-if="mostrarTudo && l.vazios" class="situacao neutro">{{ num(l.vazios) }} {{ l.vazios > 1 ? 'vazios' : 'vazio' }}</span>
                    <span v-if="l.naoVerificados" class="situacao atencao">{{ num(l.naoVerificados) }} não {{ l.naoVerificados > 1 ? 'verificados' : 'verificado' }}</span>
                    <span v-if="!l.faltam" class="situacao bom">Completa</span>
                  </div>
                </td>
              </tr>
              <tr v-if="abertas.has(chave(l))" class="detalhe">
                <td colspan="5">
                  <div class="lista-cargos" tabindex="0" :aria-label="`Cargos sem risco de ${l.unidade}`">
                    <table>
                      <thead><tr><th>Setor</th><th>Cargo sem risco</th><th class="num">Pessoas no cargo</th></tr></thead>
                      <tbody><tr v-for="(c, i) in l.sem_risco" :key="i"><td>{{ c.setor }}</td><td>{{ c.cargo }}</td><td class="num">{{ c.funcionarios ?? 'não verificado' }}</td></tr></tbody>
                    </table>
                  </div>
                  <p v-if="l.cortada" class="fraco">A lista desta unidade mostra só parte dos cargos.</p>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
    </section>
    </FiltroTabela>
  </main>
</template>

<style scoped>
.filtros { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin: 18px 0 12px; }
.filtros > input[type='search'] { width: 280px; max-width: 100%; }
.marcar { display: flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; }
.baixar { margin-left: auto; }
.quadro { padding: 0; overflow: hidden; }
.kpi.falta { border-left: 4px solid #d03b3b; }
button.kpi { display: flex; flex-direction: column; align-items: flex-start; text-align: left; }
button.kpi:hover { background: var(--superficie-2); }
button.kpi[aria-pressed='true'] { box-shadow: 0 0 0 2px var(--destaque); }
.abrir { display: flex; gap: 8px; align-items: center; background: none; border: 0; padding: 0; font: inherit; color: inherit; text-align: left; cursor: pointer; }
.abrir:disabled { cursor: default; opacity: 1; color: inherit; }
.seta { width: 12px; color: var(--destaque); font-weight: 800; }
.situacao { font-size: 12px; font-weight: 700; border-radius: 99px; padding: 3px 10px; white-space: nowrap; }
.situacoes { display: flex; flex-wrap: wrap; gap: 6px; }
.situacao.atencao { background: #fdf0d5; color: #8a5a00; }
.situacao.ruim { background: #fde8e8; color: #b02525; }
.situacao.bom { background: #e3f6e3; color: #157315; }
.situacao.neutro { background: var(--superficie-2); color: var(--texto-2); }
.detalhe > td { background: var(--superficie-2); }
.lista-cargos { max-height: 280px; overflow: auto; }
.quadro .tabela-rolagem > table > thead th { z-index: 2; }  /* o título de fora fica por cima do título da lista */
.detalhe table { width: 100%; }
.detalhe table td { background: var(--superficie); }
.vazio { margin: 0; padding: 40px 20px; text-align: center; color: var(--texto-fraco); }
</style>
