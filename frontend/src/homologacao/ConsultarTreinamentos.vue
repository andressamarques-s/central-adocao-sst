<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, salvarArquivo } from '../api.js'
import { dataBr, hojeIso } from '../periodo.js'
import { pode, telaLiberada } from '../sessao.js'
import FaixaAviso from './componentes/FaixaAviso.vue'
import Icone from './componentes/Icone.vue'
import Molde from './componentes/Molde.vue'
import Selo from './componentes/Selo.vue'
import Tabela from './componentes/Tabela.vue'
import { mensagemDe } from './dados.js'
import AgendaTreinamentos from './AgendaTreinamentos.vue'
import Comprovante from './componentes/Comprovante.vue'
import PainelImplantacao from './painel/PainelImplantacao.vue'
import ClinicasTreinadas from './ClinicasTreinadas.vue'

// A aba fica no endereço: quem sai para registrar um treinamento volta para onde estava
const route = useRoute()
const router = useRouter()
const visao = ref(['agenda', 'registros', 'clinicas'].includes(route.query.aba) ? route.query.aba : 'painel')
watch(visao, (aba) => router.replace({ query: { ...route.query, aba } }))

const linhas = ref([])
// O que o filtro da tabela deixou passar: os cartões e o CSV usam esta lista
const filtradas = ref([])
const filtro = ref({ busca: '', valores: {} }) // components/FiltroTabela.vue
const NOME_TIPO = { novo: 'Novo', revisao: 'Revisão' }
const COLUNAS_FILTRO = [
  { rotulo: 'Empresa/Unidade', valor: (t) => [t.empresa, t.unidade] },
  { rotulo: 'Treinamento', valor: (t) => t.treinamento },
  { rotulo: 'Data', valor: (t) => t.data, tipo: 'data' },
  { rotulo: 'Quem realizou', valor: (t) => t.instrutor },
  { rotulo: 'Participantes', valor: (t) => t.participantes },
  { rotulo: 'Tipo', valor: (t) => NOME_TIPO[t.tipo], lista: true },
]
const carregando = ref(true)
const falha = ref('')
const visiveis = ref(50)
const podeCancelar = computed(() => pode('consulta_treinamentos', 'exclusao'))
const colunas = computed(() => [
  { id: 'local', rotulo: 'Empresa/Unidade' }, { id: 'treinamento', rotulo: 'Treinamento' }, { id: 'data', rotulo: 'Data' },
  { id: 'instrutor', rotulo: 'Quem realizou' }, { id: 'participantes', rotulo: 'Participantes' }, { id: 'tipo', rotulo: 'Tipo' },
  { id: 'comprovante', rotulo: 'Comprovante' },
  ...(podeCancelar.value ? [{ id: 'acoes', rotulo: '' }] : []),
])

watch(filtro, () => { visiveis.value = 50 })

async function carregar() {
  carregando.value = true
  try {
    linhas.value = await api.homTreinamentos({})
    falha.value = ''
  } catch (e) {
    falha.value = mensagemDe(e)
  } finally {
    carregando.value = false
  }
}
carregar()
// A agenda anexa comprovantes: ao voltar para Registros, relê
watch(visao, (nova) => { if (nova === 'registros') carregar() })

const indicadores = computed(() => [
  { rotulo: 'Treinamentos', icone: 'livro', valor: filtradas.value.length, nota: 'no que está filtrado' },
  { rotulo: 'Participações', icone: 'grupo', valor: filtradas.value.reduce((s, t) => s + t.participantes.length, 0), nota: 'pessoas treinadas, somando os registros' },
  { rotulo: 'Unidades atendidas', icone: 'predio', valor: new Set(filtradas.value.map((t) => `${t.empresa_codigo}/${t.unidade_codigo}`)).size, nota: 'com pelo menos um treinamento' },
  { rotulo: 'Revisões', icone: 'repetir', valor: filtradas.value.filter((t) => t.tipo === 'revisao').length, nota: 'reforços de treinamento' },
])

async function cancelar(linha) {
  if (!window.confirm(`Cancelar o registro "${linha.treinamento}" de ${dataBr(linha.data)} em ${linha.unidade}?`)) return
  try {
    await api.homCancelarTreinamento(linha.id)
    await carregar()
  } catch (e) {
    falha.value = mensagemDe(e)
  }
}

// CSV do que está filtrado. Texto que começa com = + - @ ganha apóstrofo para o Excel não tratar como fórmula
function exportar() {
  const celula = (v) => `"${String(v).replace(/^([=+\-@])/, "'$1").replace(/"/g, '""')}"`
  const cabecalho = ['Empresa', 'Unidade', 'Treinamento', 'Data', 'Horário', 'Quem realizou', 'Participantes', 'Nomes', 'Tipo', 'Comprovante']
  const corpo = filtradas.value.map((t) => [t.empresa, t.unidade, t.treinamento, dataBr(t.data), t.horario, t.instrutor,
    t.participantes.length, t.participantes.join(', '), NOME_TIPO[t.tipo],
    t.da_planilha ? '' : t.comprovantes.length ? 'Sim' : 'Não'])
  const texto = '\ufeff' + [cabecalho, ...corpo].map((l) => l.map(celula).join(';')).join('\r\n')
  salvarArquivo({ arquivo: new Blob([texto], { type: 'text/csv;charset=utf-8' }), nome: `treinamentos-${hojeIso()}.csv` })
}
</script>

<template>
  <Molde titulo="Consultar treinamentos" subtitulo="Suporte de Sistemas · treinamentos aplicados nas unidades.">
    <template #aviso>
      <FaixaAviso v-if="falha" tom="alerta" class="aviso">{{ falha }}</FaixaAviso>
    </template>

    <router-link v-if="telaLiberada('registro_treinamento') && pode('registro_treinamento', 'inclusao')" :to="{ path: '/treinamentos/registrar', query: { volta: visao } }"
                 class="h-botao primario novo"><Icone nome="mais" :tamanho="16" />Novo treinamento</router-link>

    <div class="visoes" role="tablist">
      <button type="button" role="tab" :aria-selected="visao === 'painel'" @click="visao = 'painel'">Painel de implantação</button>
      <button type="button" role="tab" :aria-selected="visao === 'agenda'" @click="visao = 'agenda'">Agenda</button>
      <button type="button" role="tab" :aria-selected="visao === 'registros'" @click="visao = 'registros'">Registros</button>
      <button type="button" role="tab" :aria-selected="visao === 'clinicas'" @click="visao = 'clinicas'">Clínicas</button>
    </div>

    <PainelImplantacao v-if="visao === 'painel'" />
    <AgendaTreinamentos v-else-if="visao === 'agenda'" />
    <ClinicasTreinadas v-else-if="visao === 'clinicas'" />

    <template v-else>
    <div class="indicadores">
      <div v-for="i in indicadores" :key="i.rotulo" class="h-cartao kpi">
        <span class="h-icone"><Icone :nome="i.icone" /></span>
        <div>
          <div class="rotulo">{{ i.rotulo }}</div>
          <div class="valor">{{ i.valor }}</div>
          <div class="nota">{{ i.nota }}</div>
        </div>
      </div>
    </div>

    <div class="resumo">
      <span aria-live="polite"><b>{{ filtradas.length }}</b> resultado(s)</span>
      <button v-if="pode('consulta_treinamentos', 'exportar')" type="button" class="h-botao" :disabled="!filtradas.length" @click="exportar"><Icone nome="baixar" :tamanho="16" />Exportar CSV</button>
    </div>

    <FiltroTabela v-model:estado="filtro" :linhas="linhas" :colunas="COLUNAS_FILTRO"
                  @filtradas="filtradas = $event" v-slot="{ linhas: daTela }">
      <div class="h-cartao caixa">
        <p v-if="carregando && !linhas.length" class="vazio">Carregando…</p>
        <p v-else-if="!linhas.length" class="vazio">Nenhum treinamento registrado.</p>
        <Tabela v-else :colunas="colunas" :linhas="daTela.slice(0, visiveis)">
          <template #local="{ linha }"><b>{{ linha.empresa }}</b><br /><span class="fraco">{{ linha.unidade }}</span></template>
          <template #treinamento="{ linha }">{{ linha.treinamento }}</template>
          <template #data="{ linha }"><span class="numero">{{ dataBr(linha.data) }}</span><template v-if="linha.horario"><br /><span class="fraco numero">{{ linha.horario }}</span></template></template>
          <template #instrutor="{ linha }">{{ linha.instrutor || '—' }}</template>
          <template #participantes="{ linha }">
            <span v-if="linha.da_planilha" class="fraco">sem lista (veio da planilha)</span>
            <template v-else>
              <b>{{ linha.participantes.length }}</b> · {{ linha.participantes.slice(0, 2).join(', ') }}
              <span v-if="linha.participantes.length > 2" class="mais" :title="linha.participantes.slice(2).join(', ')">+{{ linha.participantes.length - 2 }}</span>
            </template>
          </template>
          <template #tipo="{ linha }"><Selo :tom="linha.tipo === 'novo' ? 'info' : 'revisao'">{{ linha.tipo === 'novo' ? 'Novo' : 'Revisão' }}</Selo></template>
          <template #comprovante="{ linha }">
            <span v-if="linha.da_planilha" class="fraco">—</span>
            <Comprovante v-else :comprovantes="linha.comprovantes" :registros="[linha.id]" :falta="!linha.comprovantes.length"
                         @mudou="carregar" @erro="falha = $event" />
          </template>
          <template #acoes="{ linha }"><button type="button" class="h-botao pequeno" @click="cancelar(linha)">Cancelar</button></template>
        </Tabela>
        <p v-if="daTela.length > visiveis" class="vazio-mais"><button type="button" class="h-botao" @click="visiveis += 50">Mostrar mais</button></p>
      </div>
    </FiltroTabela>
    </template>
  </Molde>
</template>

<style scoped>
.aviso { margin-bottom: 18px; }
.proto .novo { float: right; height: 44px; margin-top: 14px; border: 1px solid var(--marca); border-radius: 10px; text-decoration: none; }
.proto .novo:hover { color: var(--destaque-texto); }
.visoes { display: inline-flex; gap: 4px; margin: 14px 0; padding: 4px; border: 1px solid var(--borda); border-radius: 12px; }
.visoes button { background: none; border: 0; border-radius: 9px; padding: 7px 16px; font: inherit; font-weight: 700; color: var(--texto-2); cursor: pointer; }
.visoes button[aria-selected='true'] { background: var(--marca); color: #fff; }
.indicadores { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; margin-top: 14px; }
.indicadores .kpi { display: flex; align-items: flex-start; gap: 12px; padding: 16px; }
.resumo { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin: 18px 0 10px; }
.caixa { padding: 0; overflow: hidden; }
.mais { font-size: 12px; font-weight: 700; padding: 1px 7px; margin-left: 4px; border-radius: 99px; background: var(--superficie-2); color: var(--texto-2); }
.vazio-mais { margin: 0; padding: 14px; text-align: center; border-top: 1px solid var(--borda); }
.vazio { margin: 0; padding: 40px 20px; text-align: center; color: var(--texto-fraco); }
</style>
