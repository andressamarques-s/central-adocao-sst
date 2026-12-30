<script setup>
// Ficha de homologação por unidade: cabeçalho com o uso do SOC (Ativo, Atenção ou Ocioso) e duas abas
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import Autocompletar from '../components/Autocompletar.vue'
import AcompanhamentoHistorico from './AcompanhamentoHistorico.vue'
import Campo from './componentes/Campo.vue'
import FaixaAviso from './componentes/FaixaAviso.vue'
import Icone from './componentes/Icone.vue'
import Molde from './componentes/Molde.vue'
import Selo from './componentes/Selo.vue'
import { carregarOpcoes, mensagemDe, opcoes, quandoUsou, SITUACAO_USO, STATUS_UNIDADE, useUnidades } from './dados.js'
import FichaHomologacao from './FichaHomologacao.vue'

const route = useRoute()
const router = useRouter()
// A unidade escolhida fica no endereço: recarregar ou mandar o link abre a mesma ficha
const empresa = ref(String(route.query.empresa || ''))
const unidade = ref(String(route.query.unidade || ''))
const unidades = useUnidades(() => empresa.value)
const ano = ref(String(route.query.ano || ''))  // vazio: o ano corrente
const aba = ref('ficha')
const ficha = ref(null)
const carregando = ref(false)
const falha = ref('')

let pedido = 0
async function carregar() {
  const meu = ++pedido
  falha.value = ''
  if (!empresa.value || !unidade.value) { ficha.value = null; return }
  carregando.value = true
  try {
    const dados = await api.homFicha(empresa.value, unidade.value, ano.value)
    if (meu === pedido) ficha.value = dados
  } catch (e) {
    if (meu === pedido) { falha.value = mensagemDe(e); ficha.value = null }
  } finally {
    if (meu === pedido) carregando.value = false
  }
}
watch(unidade, (valor, anterior) => {
  ficha.value = null
  if (anterior !== undefined) ano.value = ''  // outra unidade abre no ano corrente
  if (route.query.unidade !== valor) router.replace({ query: valor ? { empresa: empresa.value, unidade: valor } : {} })
  carregar()
}, { immediate: true })
carregarOpcoes()

// Cada ano tem a sua ficha; a de ano anterior é só consulta
const leitura = computed(() => !!ficha.value && !ficha.value.atual)
function mudarAno(valor) {
  ano.value = valor === String(ficha.value.anos[0]) ? '' : valor
  router.replace({ query: { ...route.query, ano: ano.value || undefined } })
  carregar()
}

const status = computed(() => STATUS_UNIDADE[ficha.value?.uso.status] || ['Sem medida', 'info'])
// Só o que puxa a unidade para baixo: módulo contado e fora de Ativo, ou em implantação
const pontos = computed(() => (ficha.value?.uso.modulos || [])
  .filter((m) => (m.conta && m.situacao !== 'ATIVO') || m.situacao === 'IMPLANTACAO')
  .map((m) => {
    if (m.situacao === 'IMPLANTACAO') return `${m.nome}: unidade treinada, uso avaliado a partir de ${quandoUsou(m).replace('até ', '')}`
    if (m.situacao === 'SEM MOVIMENTO') return `${m.nome}: nenhum registro no SOC`
    return `${m.nome}: último registro ${quandoUsou(m)}`
  })
  .concat((ficha.value?.frentes || []).flatMap((f) => f.passos.filter((p) => p.alerta)
    .map((p) => `${p.texto}: não encontrado mais (${p.feito.origem_nome})`))))
</script>

<template>
  <Molde titulo="Acompanhamento de homologação" subtitulo="Ficha de homologação por unidade.">
    <div class="seletor">
      <Campo rotulo="Instituição/Associação">
        <Autocompletar :model-value="empresa" :opcoes="opcoes.empresas" vazio="Selecione a instituição" rotulo="Instituição/Associação"
                       limpavel @update:model-value="(v) => { empresa = v; unidade = '' }" />
      </Campo>
      <Campo rotulo="Unidade">
        <Autocompletar v-model="unidade" :opcoes="unidades" :desabilitado="!empresa" rotulo="Unidade" limpavel
                       :vazio="empresa ? 'Selecione a unidade' : 'Escolha a instituição primeiro'" />
      </Campo>
      <Campo v-if="ficha" v-slot="{ atributos }" rotulo="Ano">
        <select v-bind="atributos" :value="String(ficha.ano)" @change="mudarAno($event.target.value)">
          <option v-for="a in ficha.anos" :key="a" :value="String(a)">{{ a }}</option>
        </select>
      </Campo>
    </div>

    <FaixaAviso v-if="falha || opcoes.erro" tom="alerta">{{ falha || opcoes.erro }}</FaixaAviso>
    <p v-if="!ficha" class="h-cartao vazio">{{ carregando ? 'Carregando…' : 'Escolha a instituição e a unidade para ver a ficha.' }}</p>

    <template v-else>
    <FaixaAviso v-if="leitura" class="consulta" tom="alerta">Ficha de {{ ficha.ano }}: só para consulta.</FaixaAviso>
    <section class="h-cartao cabecalho" aria-label="Situação da unidade">
      <div class="faixa">
        <span class="predio"><Icone nome="predio" :tamanho="26" /></span>
        <div class="nome">
          <h2>{{ ficha.unidade.nome }}</h2>
          <p>{{ ficha.empresa.nome }}</p>
        </div>
        <div v-if="!leitura" aria-live="polite">
          <Selo grande :tom="status[1]"><Icone :nome="status[1] === 'ok' ? 'ok' : 'alerta'" />{{ status[0] }}</Selo>
        </div>
      </div>
      <div v-if="!leitura" class="situacao">
        <b>{{ ficha.uso.em_uso }} de {{ ficha.uso.considerados }} módulos em uso</b>
        <ul class="modulos">
          <li v-for="m in ficha.uso.modulos" :key="m.chave" :class="SITUACAO_USO[m.situacao]?.[1]">
            <span class="barra"></span>
            <b>{{ m.nome }}</b>
            <span>{{ SITUACAO_USO[m.situacao]?.[0] || m.situacao }}</span>
          </li>
        </ul>
        <div v-if="pontos.length" class="pontos">
          <b>Pontos de atenção:</b>
          <ul><li v-for="p in pontos" :key="p">{{ p }}</li></ul>
        </div>
      </div>
    </section>

    <div class="h-abas" role="tablist">
      <button type="button" role="tab" :aria-selected="aba === 'ficha'" @click="aba = 'ficha'"><Icone nome="prancheta" :tamanho="16" />Ficha de homologação</button>
      <button type="button" role="tab" :aria-selected="aba === 'historico'" @click="aba = 'historico'"><Icone nome="relogio" :tamanho="16" />Acompanhamento e histórico</button>
    </div>

    <!-- :key recomeça os formulários ao trocar de unidade; v-show mantém o que foi digitado ao trocar de aba -->
    <FichaHomologacao v-show="aba === 'ficha'" :key="`f-${empresa}-${unidade}-${ficha.ano}`" :ficha="ficha" :leitura="leitura" :empresa="empresa" :unidade="unidade" @mudou="carregar"
                      @historico="aba = 'historico'" />
    <AcompanhamentoHistorico v-show="aba === 'historico'" :key="`h-${empresa}-${unidade}-${ficha.ano}`" :ficha="ficha" :leitura="leitura" :empresa="empresa" :unidade="unidade" @mudou="carregar" />
    </template>
  </Molde>
</template>

<style scoped>
.vazio { margin: 0; text-align: center; color: var(--texto-fraco); padding: 40px 20px; }
.seletor { display: grid; grid-template-columns: repeat(2, minmax(0, 380px)) 130px; gap: 14px; margin-bottom: 16px; }
@media (max-width: 760px) { .seletor { grid-template-columns: minmax(0, 1fr); } }
.consulta { margin-bottom: 14px; }
.cabecalho { padding: 0; overflow: hidden; }
.faixa { display: flex; flex-wrap: wrap; align-items: center; gap: 16px; padding: 20px 22px; background: var(--marca-fixa); color: #fff; }
.predio { width: 48px; height: 48px; flex: none; border-radius: 12px; display: grid; place-items: center; background: rgba(255, 255, 255, .14); }
.nome { flex: 1; min-width: 200px; }
.nome h2 { color: #fff; font-size: 20px; }
.nome p { margin: 2px 0 0; color: rgba(255, 255, 255, .82); }
.situacao { padding: 16px 22px 18px; font-size: 13px; }
.modulos { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 10px; list-style: none; margin: 10px 0 0; padding: 0; }
@media (max-width: 1100px) { .modulos { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
@media (max-width: 600px) { .modulos { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.modulos li { display: flex; flex-direction: column; gap: 2px; color: var(--texto-2); }
.modulos li b { color: var(--texto); margin-top: 6px; }
.barra { height: 8px; border-radius: 99px; background: var(--borda); }
.ativo .barra { background: var(--st-ativo); }
.atencao .barra { background: var(--st-atencao); }
.ocioso .barra { background: var(--st-ocioso); }
.sem .barra { background: var(--st-sem); }
.implantacao .barra { background: repeating-linear-gradient(90deg, var(--apoio) 0 8px, var(--apoio-fundo) 8px 14px); }
.fora { opacity: .6; }
.pontos { border-top: 1px solid var(--borda); margin-top: 14px; padding-top: 12px; }
.pontos ul { margin: 6px 0 0; padding-left: 18px; color: var(--texto-2); }
</style>
