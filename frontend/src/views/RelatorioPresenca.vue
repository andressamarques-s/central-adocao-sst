<script setup>
// Relatório de presença em treinamentos: "Lista de Presença em Treinamento" (A4 paisagem), por união, campo, unidade, mês e treinamento.
// A prévia é o mesmo HTML que o servidor imprime em PDF.
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api, salvarArquivo } from '../api.js'
import ListaMarcavel from '../components/ListaMarcavel.vue'
import { pode, sessao } from '../sessao.js'
import { dataBr, usarFiltrosPresenca } from '../presenca.js'

const { opcoes, filtro, camposDisponiveis, unidadesDisponiveis, periodo, paraApi, limparExcedentes, carregarOpcoes, aoEscolherUniao, aplicar } = usarFiltrosPresenca()

const route = useRoute()
const erro = ref('')
const aviso = ref('')
const html = ref('')
const quadro = ref(null)
const altura = ref(900)
const ocupado = ref('')   // o que está sendo feito: 'previa', 'pdf', 'todos', 'email', 'sem-pdf', 'sem-excel'
const salvos = ref([])
const salvoEscolhido = ref('')
const nomeNovo = ref('')
const email = ref(null)   // e-mail aberto para conferência
// A chave do topo escolhe o relatório: 'presenca' (registros de presença) ou 'sem' (unidades sem registro de presença).
// Quem vem do botão "Relatório" do card do painel já abre em 'sem'.
const podeIndicador = computed(() => pode('presenca_painel', 'consulta'))   // a API do "sem registros" é a do Painel
const modo = ref(route.query.indicador === 'sem-treinamento' && podeIndicador.value ? 'sem' : 'presenca')
const semRegistros = computed(() => modo.value === 'sem')
function alternarModo() {
  modo.value = semRegistros.value ? 'presenca' : 'sem'
  html.value = ''   // a prévia do outro relatório não vale mais
  email.value = null
  erro.value = aviso.value = ''
}
const enviando = ref(false)

onMounted(async () => {
  try {
    await carregarOpcoes()
    if (pode('presenca_relatorio', 'consulta')) salvos.value = await api.presencaFiltrosSalvos()
    if (route.query.indicador === 'sem-treinamento') {   // veio do botão "Relatório" do card do painel: traz os filtros de lá
      try { aplicar(JSON.parse(route.query.filtros || '{}')) } catch { /* filtros ilegíveis: segue com a tela limpa */ }
      aviso.value = 'Filtros do painel carregados.'
    }
  } catch (e) {
    erro.value = e.message
  }
})

// União ou campos mudaram: tira do filtro o que deixou de ser oferecido (unidade de outro campo, por exemplo)
watch(() => [filtro.uniao, filtro.campos], limparExcedentes)
const podeExportar = computed(() => pode('presenca_relatorio', 'exportar'))
const podeEnviar = computed(() => sessao.enviar_email)
const rotuloPeriodo = computed(() => (periodo.value.inicio || periodo.value.fim ? `${dataBr(periodo.value.inicio)} a ${dataBr(periodo.value.fim)}` : 'todo o período'))

async function executar(que, fazer) {
  erro.value = aviso.value = ''
  ocupado.value = que
  try {
    await fazer()
  } catch (e) {
    erro.value = e.message
  } finally {
    ocupado.value = ''
  }
}

const previsualizar = () => executar('previa', async () => {
  html.value = semRegistros.value
    ? await api.presencaSemTreinoHtml(paraApi.value)
    : await api.presencaRelatorioHtml(paraApi.value)
  await nextTick()
})
const baixar = (todos) => executar(todos ? 'todos' : 'pdf', async () => salvarArquivo(await api.presencaPdf(paraApi.value, { todos })))

// Relatório "sem registros de presença": PDF (A4 paisagem) ou Excel, com os filtros desta tela
const baixarSemTreino = (formato) => executar(`sem-${formato}`, async () => {
  const baixar = formato === 'pdf' ? api.presencaSemTreinoPdf : api.presencaSemTreinoExcel
  salvarArquivo(await baixar(paraApi.value))
})

// A prévia: as páginas têm 297 mm de largura; encolhe para caber e cresce até a altura do conteúdo
function ajustarPrevia() {
  const doc = quadro.value?.contentDocument
  if (!doc) return
  const largura = quadro.value.clientWidth
  const zoom = Math.min(1, (largura - 4) / 1160)
  doc.body.style.zoom = zoom
  doc.body.style.background = 'transparent'
  altura.value = Math.ceil(doc.documentElement.scrollHeight) + 8
}

// Filtros salvos
function carregarSalvo() {
  const f = salvos.value.find((s) => s.nome === salvoEscolhido.value)
  if (f) { aplicar(f.filtros); html.value = ''; aviso.value = `Filtro “${f.nome}” carregado.` }
}
const salvarFiltro = () => executar('salvar', async () => {
  const nome = nomeNovo.value.trim()
  if (!nome) throw new Error('Dê um nome ao filtro.')
  await api.salvarFiltroPresenca(nome, paraApi.value)
  salvos.value = await api.presencaFiltrosSalvos()
  salvoEscolhido.value = nome
  nomeNovo.value = ''
  aviso.value = `Filtro “${nome}” salvo.`
})
const excluirSalvo = () => executar('excluir', async () => {
  await api.excluirFiltroPresenca(salvoEscolhido.value)
  salvos.value = await api.presencaFiltrosSalvos()
  salvoEscolhido.value = ''
})

// E-mail ao campo institucional (um campo por vez: ninguém recebe nome e CPF de outro campo)
const abrirEmail = () => executar('email', async () => {
  if (filtro.campos.length > 1) throw new Error('Marque um único campo (ou deixe em Todos) para enviar o e-mail.')
  const padrao = await api.presencaEmailPadrao(paraApi.value)
  if (!padrao.registros) throw new Error('Este campo não tem registros nos filtros escolhidos.')
  const caixa = padrao.remetentes.find((r) => r.chave)
  email.value = { ...padrao, remetente: caixa?.email || '', testeParaMim: false }
})
async function enviarEmail() {
  const e = email.value
  enviando.value = true
  erro.value = aviso.value = ''
  try {
    const r = await api.presencaEnviarEmail({
      ...paraApi.value, campo: e.campo, remetente: e.remetente, para: e.para, copia: e.copia, assunto: e.assunto, corpo: e.corpo,
      ...(e.testeParaMim ? { teste_para: e.meu_email } : {}),
    })
    aviso.value = r.teste ? `E-mail de teste enviado para ${r.para.join(', ')}.` : `E-mail enviado para ${r.para.join(', ')} com o relatório do campo ${e.campo} (${r.registros} registros).`
    email.value = null
  } catch (x) {
    erro.value = x.message
  } finally {
    enviando.value = false
  }
}
const remetenteComChave = computed(() => email.value?.remetentes.some((r) => r.chave && r.email === email.value.remetente))
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>{{ semRegistros ? 'Unidades sem registro de presença' : 'Relatório de presença em treinamentos' }}</h1>
        <p v-if="semRegistros" class="subtitulo">Quais unidades da lista oficial não têm nenhuma presença registrada em treinamento nos filtros escolhidos. Dados da planilha do Suporte.</p>
        <p v-else class="subtitulo">Gere a lista de presença em treinamento em PDF, por união, campo ou unidade. Dados da planilha do Suporte.</p>
      </div>
      <router-link v-if="pode('presenca_painel', 'consulta')" class="botao-link" to="/treinamentos/painel">Ir para o painel</router-link>
    </div>

    <div v-if="podeIndicador" class="modo" role="group" aria-label="Qual relatório emitir">
      <span :class="{ ativo: !semRegistros }">Registros de presença</span>
      <button type="button" class="chave" role="switch" :aria-checked="semRegistros" :disabled="!!ocupado"
        aria-label="Trocar entre registros de presença e sem registros de presença" @click="alternarModo"><i /></button>
      <span :class="{ ativo: semRegistros }">Sem registros de presença</span>
    </div>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-if="aviso" class="ok" role="status">{{ aviso }}</p>

    <section class="cartao salvos" aria-label="Filtros salvos">
      <label class="campo"><span class="rotulo">Filtros salvos</span>
        <select v-model="salvoEscolhido">
          <option value="">Selecione</option>
          <option v-for="s in salvos" :key="s.nome" :value="s.nome">{{ s.nome }}</option>
        </select>
      </label>
      <button type="button" :disabled="!salvoEscolhido" @click="carregarSalvo">Carregar</button>
      <button type="button" class="perigo" :disabled="!salvoEscolhido || !!ocupado" @click="excluirSalvo">Excluir</button>
      <label class="campo"><span class="rotulo">Salvar o filtro atual como</span>
        <input v-model="nomeNovo" type="text" maxlength="80" placeholder="Ex.: AY1 - mensal" @keydown.enter="salvarFiltro" />
      </label>
      <button type="button" :disabled="!nomeNovo.trim() || !!ocupado" @click="salvarFiltro">Salvar filtro atual</button>
    </section>

    <div class="grade">
      <section class="cartao filtros" aria-label="Filtros do relatório">
        <label class="campo"><span class="rotulo">União</span>
          <select v-model="filtro.uniao" @change="aoEscolherUniao">
            <option value="">Todas</option>
            <option v-for="u in opcoes.unioes" :key="u.id" :value="u.id">{{ u.nome }}</option>
          </select>
        </label>
        <ListaMarcavel v-model="filtro.campos" rotulo="Campo institucional" :opcoes="camposDisponiveis" placeholder="Buscar campo" />
        <ListaMarcavel v-model="filtro.unidades" rotulo="Unidade" :opcoes="unidadesDisponiveis" placeholder="Buscar unidade" todos="Todas" />
        <div class="campo">
          <label v-if="!filtro.personalizado" class="campo"><span class="rotulo">Mês de referência</span>
            <select v-model="filtro.mes">
              <option value="">Todos</option>
              <option v-for="m in opcoes.meses" :key="m.valor" :value="m.valor">{{ m.valor.split('-').reverse().join('/') }}</option>
            </select>
          </label>
          <div v-else class="duas">
            <label class="campo"><span class="rotulo">De</span><input v-model="filtro.de" type="date" /></label>
            <label class="campo"><span class="rotulo">Até</span><input v-model="filtro.ate" type="date" /></label>
          </div>
          <label class="marca"><input v-model="filtro.personalizado" type="checkbox" /> Usar período personalizado</label>
        </div>
        <ListaMarcavel v-model="filtro.treinamentos" rotulo="Treinamento" :opcoes="opcoes.treinamentos.map((t) => ({ valor: t, rotulo: t }))" placeholder="Buscar treinamento" />
        <ListaMarcavel v-model="filtro.profissionais" rotulo="Profissional" :opcoes="opcoes.profissionais.map((t) => ({ valor: t, rotulo: t }))" placeholder="Buscar profissional" />
      </section>

      <div class="resultado">
        <section class="cartao acoes" aria-label="Ações">
          <button type="button" :disabled="!!ocupado" @click="previsualizar">{{ ocupado === 'previa' ? 'Montando…' : 'Pré-visualizar' }}</button>
          <template v-if="!semRegistros">
            <button v-if="podeExportar" type="button" class="primario" :disabled="!!ocupado" @click="baixar(false)">{{ ocupado === 'pdf' ? 'Gerando PDF…' : 'Baixar PDF' }}</button>
            <button v-if="podeExportar" type="button" class="todos" :disabled="!!ocupado" @click="baixar(true)"
                    title="Um PDF por campo, num arquivo ZIP">{{ ocupado === 'todos' ? 'Gerando…' : 'Gerar todos os campos' }}</button>
            <button v-if="podeEnviar" type="button" class="primario largo" :disabled="!!ocupado" @click="abrirEmail">Enviar e-mail ao campo institucional</button>
            <p class="fraco largo">Período: {{ rotuloPeriodo }}. O e-mail leva só o campo marcado, com o PDF em anexo.</p>
          </template>
          <template v-else>
            <button v-if="podeExportar" type="button" class="primario" :disabled="!!ocupado" @click="baixarSemTreino('pdf')">{{ ocupado === 'sem-pdf' ? 'Gerando PDF…' : 'Baixar PDF' }}</button>
            <button v-if="podeExportar" type="button" :disabled="!!ocupado" @click="baixarSemTreino('excel')">{{ ocupado === 'sem-excel' ? 'Gerando planilha…' : 'Baixar Excel' }}</button>
            <p class="fraco largo">Período: {{ rotuloPeriodo }}. Com mais de um campo, o relatório mostra os campos sem presença; com um campo só, lista as unidades dele.</p>
          </template>
        </section>

        <section v-if="email" class="cartao email" aria-label="Conferir e-mail">
          <h2>Conferir e-mail antes de enviar</h2>
          <label class="campo"><span class="rotulo">De (caixa de envio)</span>
            <select v-model="email.remetente">
              <option value="" disabled>Escolha</option>
              <option v-for="r in email.remetentes" :key="r.email" :value="r.email">{{ r.email }}{{ r.chave ? '' : ' (sem chave: não envia)' }}</option>
            </select>
          </label>
          <p v-if="email.remetente && !remetenteComChave" class="erro">Este endereço não tem chave de envio. Escolha uma caixa com chave.</p>
          <label class="campo"><span class="rotulo">{{ email.campo === 'TODOS' ? 'Para (todos os campos institucionais)' : `Para (responsável do campo ${email.campo})` }}</span>
            <input v-model="email.para" type="text" placeholder="e-mail@exemplo.org" />
          </label>
          <p v-if="!email.para" class="fraco">Sem e-mail cadastrado para {{ email.campo === 'TODOS' ? 'todos os campos' : email.campo }}: informe aqui ou cadastre em Administração &gt; Campos institucionais.</p>
          <label class="campo"><span class="rotulo">Cópia</span><input v-model="email.copia" type="text" /></label>
          <label class="campo"><span class="rotulo">Assunto</span><input v-model="email.assunto" type="text" /></label>
          <label class="campo"><span class="rotulo">Mensagem</span><textarea v-model="email.corpo" rows="9" /></label>
          <div class="anexo">Anexo: {{ email.anexo }} · {{ email.registros }} registros</div>
          <label class="marca"><input v-model="email.testeParaMim" type="checkbox" :disabled="!email.meu_email" /> Enviar só um teste para o meu e-mail ({{ email.meu_email || 'sem e-mail no cadastro' }})</label>
          <div class="botoes">
            <button type="button" class="primario" :disabled="enviando || !remetenteComChave || (!email.para && !email.testeParaMim)" @click="enviarEmail">
              {{ enviando ? 'Enviando…' : email.testeParaMim ? 'Enviar teste' : 'Enviar e-mail' }}</button>
            <button type="button" :disabled="enviando" @click="email = null">Cancelar</button>
          </div>
        </section>

        <section class="cartao previa" aria-label="Pré-visualização do PDF">
          <p class="fraco">Pré-visualização · A4 paisagem · o PDF baixado é este mesmo documento</p>
          <iframe v-if="html" ref="quadro" title="Pré-visualização do relatório" :srcdoc="html" :style="{ height: altura + 'px' }" @load="ajustarPrevia" />
          <p v-else class="vazio fraco">Escolha os filtros e clique em “Pré-visualizar”.</p>
        </section>
      </div>
    </div>
  </main>
</template>

<style scoped>
.pagina { display: flex; flex-direction: column; gap: 16px; }
.salvos { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 12px; }
.salvos .campo { min-width: 220px; }
.grade { display: grid; grid-template-columns: minmax(0, 320px) minmax(0, 1fr); gap: 16px; align-items: start; }
@media (max-width: 1000px) { .grade { grid-template-columns: 1fr; } }
.filtros { display: flex; flex-direction: column; gap: 14px; }
.campo { display: flex; flex-direction: column; gap: 4px; }
.rotulo { font-weight: 600; font-size: 13px; }
.duas { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 8px; }
.duas input, .duas .campo { min-width: 0; width: 100%; box-sizing: border-box; }
.marca { display: flex; align-items: center; gap: 8px; font-size: 13px; margin-top: 6px; }
.resultado { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.acoes { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.acoes .todos { margin-left: auto; background: #1f6b34; border-color: #1f6b34; color: #fff; }
.largo { width: 100%; margin: 0; }
button.perigo { color: var(--erro); }
.ok { background: #e3f2e6; color: #1b5e20; border-radius: 10px; padding: 12px 14px; font-weight: 600; margin: 0; }
.email { border: 2px solid var(--marca); display: flex; flex-direction: column; gap: 10px; }
.email textarea { line-height: 1.5; }
.anexo { background: var(--superficie-2); border-radius: 10px; padding: 10px 12px; font-weight: 600; font-size: 13px; }
.botoes { display: flex; gap: 10px; flex-wrap: wrap; }
.previa iframe { width: 100%; border: 0; background: transparent; display: block; }
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; }
.botao-link { background: var(--marca); color: var(--destaque-texto); padding: 8px 16px; border-radius: 8px; font-weight: 600; text-decoration: none; }
.vazio { padding: 40px 0; text-align: center; }
.modo { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; font-weight: 600; }
.modo span { color: var(--texto-fraco); transition: color .15s; }
.modo span.ativo { color: var(--texto); }
.chave { position: relative; width: 54px; height: 28px; padding: 0; border: 0; border-radius: 999px; background: #1f8a4c; transition: background .15s; }   /* verde: registros de presença */
.chave[aria-checked='true'] { background: #e0526c; }   /* vermelho: sem registros de presença */
.chave i { position: absolute; top: 3px; left: 3px; width: 22px; height: 22px; border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0, 0, 0, .3); transition: transform .15s; }
.chave[aria-checked='true'] i { transform: translateX(26px); }
.chave:disabled { opacity: .6; cursor: wait; }
</style>