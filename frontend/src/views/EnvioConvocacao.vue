<script setup>
import FiltroTabela from '../components/FiltroTabela.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import Autocompletar from '../components/Autocompletar.vue'
import { dataBr } from '../periodo.js'
import { pode, sessao } from '../sessao.js'

// Envio do relatório de convocação ao responsável das unidades (só a equipe). Um e-mail pode levar
// várias unidades: cada uma vai em um PDF anexo próprio. O PDF é restrito: código da empresa, empresa,
// unidade, CNPJ, nome, CPF e tipo de exame - nada dos controles internos.
const route = useRoute()
const router = useRouter()

// Vai o que está pendente até o fim do mês escolhido (padrão: o mês atual), o mesmo corte da tela e da
// exportação da Convocação: vencidos, do mês e sem data.
function mesAtual() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

// Escolhas na URL: dá para voltar às mesmas unidades
const empresa = computed(() => route.query.empresa || '')
const escolhidas = computed(() => (route.query.unidades || route.query.unidade || '').split(',').filter(Boolean))
const mes = computed(() => (/^\d{4}-\d{2}$/.test(route.query.mes || '') ? route.query.mes : mesAtual()))

const empresas = ref([])
const base = ref({ remetente: '', configurado: false })
const unidades = ref([])
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')
const chaveBusca = ref(0) // remonta a busca de unidade depois de cada escolha, para o campo voltar vazio

const email = ref({ destinatarios: '', assunto: '', corpo: '' })
const novoEmail = ref('')
const vinculando = ref(false)
const erroVinculo = ref('')
const baixando = ref('')
const enviando = ref(false)
const erroEnvio = ref('')
const enviado = ref('')

onMounted(async () => {
  try {
    const [lista, config] = await Promise.all([api.empresas(), api.envioConvocacao({})])
    empresas.value = lista.empresas
    base.value = config
  } catch (e) {
    erro.value = e.message
  }
})

watch(empresa, async (codigo) => {
  unidades.value = []
  if (!codigo) return
  try {
    unidades.value = (await api.envioConvocacao({ empresa: codigo })).unidades
  } catch (e) {
    erro.value = e.message === 'Erro 404' ? 'Empresa não encontrada ou sem acesso para o seu usuário.' : e.message
  }
}, { immediate: true })

// Destinatários sugeridos = e-mails vinculados às unidades escolhidas; não sobrescreve o que a pessoa digitou
let sugestaoAnterior = ''
function sugerirDestinatarios() {
  const sugestao = [...new Set((dados.value?.escolhidas || []).flatMap((u) => u.emails.map((c) => c.email)))].join(', ')
  if (!email.value.destinatarios.trim() || email.value.destinatarios === sugestaoAnterior) email.value.destinatarios = sugestao
  sugestaoAnterior = sugestao
}

async function carregar({ texto = true } = {}) {
  enviado.value = ''
  erroEnvio.value = ''
  if (!empresa.value || !escolhidas.value.length) { dados.value = null; return }
  carregando.value = true
  erro.value = ''
  try {
    dados.value = await api.envioConvocacao({ empresa: empresa.value, unidades: escolhidas.value, mes: mes.value })
    // Texto padrão a cada seleção; o destinatário sai dos vínculos
    if (texto) email.value = { ...email.value, assunto: dados.value.assunto, corpo: dados.value.corpo }
    sugerirDestinatarios()
  } catch (e) {
    erro.value = e.message === 'Erro 404' ? 'Unidade não encontrada na convocação desta empresa.' : e.message
  } finally {
    carregando.value = false
  }
}
watch([empresa, escolhidas, mes], () => carregar(), { immediate: true })

function mudar(campos) {
  const { unidade, ...resto } = route.query // `unidade` (uma só) é o formato antigo do link
  router.replace({ query: { ...resto, ...campos } })
}

const disponiveis = computed(() => unidades.value.filter((u) => !escolhidas.value.includes(u.codigo)))
const nomeDa = (codigo) => unidades.value.find((u) => u.codigo === codigo)?.nome || codigo
function adicionar(codigo) {
  if (!codigo) return
  mudar({ unidades: [...escolhidas.value, codigo].join(',') })
  chaveBusca.value++
}
function remover(codigo) {
  mudar({ unidades: escolhidas.value.filter((c) => c !== codigo).join(',') || undefined })
}
function todas() {
  mudar({ unidades: unidades.value.map((u) => u.codigo).join(',') || undefined })
}

const lista = computed(() => dados.value?.escolhidas || [])
const COLUNAS_FUNCIONARIOS = [
  { rotulo: 'Funcionário', valor: (f) => f.nome },
  { rotulo: 'Tipo de exame', valor: (f) => f.tipo, lista: true },
]
const COLUNAS_ENVIOS = [
  { rotulo: 'Quando', valor: (e) => e.em.slice(0, 10), tipo: 'data' },
  { rotulo: 'Unidade', valor: (e) => e.unidade },
  { rotulo: 'Por', valor: (e) => e.por },
  { rotulo: 'Para', valor: (e) => e.destinatarios },
  { rotulo: 'Funcionários', valor: (e) => e.funcionarios, tipo: 'num', semBusca: true },
  { rotulo: 'Resultado', valor: (e) => (e.sucesso ? 'Enviado' : 'Falhou'), lista: true },
]
const comPendentes = computed(() => lista.value.filter((u) => u.funcionarios.length))
const total = computed(() => comPendentes.value.reduce((s, u) => s + u.funcionarios.length, 0))
const comComplementares = (u) => u.funcionarios.filter((f) => f.tipo !== 'Exame clínico').length
const podeEnviar = computed(() => base.value.configurado && total.value && email.value.destinatarios.trim()
  && email.value.assunto.trim() && email.value.corpo.trim() && !enviando.value)

async function baixarPdf(u) {
  baixando.value = u.codigo
  erroEnvio.value = ''
  try {
    const { arquivo, nome } = await api.pdfConvocacao({ empresa: empresa.value, unidade: u.codigo, mes: mes.value })
    const link = document.createElement('a')
    link.href = URL.createObjectURL(arquivo)
    link.download = nome
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 10000)
  } catch (e) {
    erroEnvio.value = e.message
  } finally {
    baixando.value = ''
  }
}

// Vínculo e-mail ↔ unidade: o endereço digitado vale para todas as unidades escolhidas
async function vincular() {
  erroVinculo.value = ''
  vinculando.value = true
  try {
    await api.vincularEmail({ empresa: empresa.value, unidades: escolhidas.value, email: novoEmail.value })
    novoEmail.value = ''
    unidades.value = (await api.envioConvocacao({ empresa: empresa.value })).unidades
    await carregar({ texto: false })
  } catch (e) {
    erroVinculo.value = e.message
  } finally {
    vinculando.value = false
  }
}
async function desvincular(contato) {
  erroVinculo.value = ''
  try {
    await api.desvincularEmail(contato.id)
    unidades.value = (await api.envioConvocacao({ empresa: empresa.value })).unidades
    await carregar({ texto: false })
  } catch (e) {
    erroVinculo.value = e.message
  }
}

async function enviar() {
  const para = email.value.destinatarios.trim()
  const nomes = comPendentes.value.map((u) => u.nome).join(', ')
  if (!window.confirm(`Enviar a convocação de ${nomes} (${total.value} funcionário(s), ${comPendentes.value.length} anexo(s)) para ${para}?`)) return
  enviando.value = true
  erroEnvio.value = ''
  enviado.value = ''
  try {
    const r = await api.enviarConvocacao({ empresa: empresa.value, unidades: escolhidas.value, mes: mes.value, ...email.value })
    enviado.value = `E-mail enviado para ${r.destinatarios.join(', ')} com ${r.anexos} anexo(s) e ${r.funcionarios} funcionário(s).`
    dados.value.envios = (await api.envioConvocacao({ empresa: empresa.value, unidades: escolhidas.value, mes: mes.value })).envios
  } catch (e) {
    erroEnvio.value = e.message
  } finally {
    enviando.value = false
  }
}
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>Envio da convocação às unidades</h1>
        <p class="subtitulo">Relatório restrito dos exames clínicos pendentes das unidades, enviado por e-mail ao responsável. Cada unidade vai em um PDF anexo.</p>
      </div>
    </div>

    <p v-if="!base.configurado" class="cartao aviso" role="status">
      <b>Envio por e-mail ainda não configurado.</b>
      Enquanto isso, a prévia e o "Baixar PDF" já funcionam.
    </p>
    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>

    <!-- A. Filtros -->
    <section class="cartao bloco">
      <h2><span class="passo">1</span> Empresa e unidades</h2>
      <div class="filtros">
        <label>
          <span class="fraco">Empresa</span>
          <Autocompletar :model-value="empresa" :opcoes="empresas" vazio="Escolha a empresa" rotulo="Empresa"
            @update:model-value="v => mudar({ empresa: v || undefined, unidades: undefined })" />
        </label>
        <label>
          <span class="fraco">Adicionar unidade</span>
          <Autocompletar :key="chaveBusca" model-value="" :opcoes="disponiveis" :desabilitado="!empresa || !disponiveis.length"
            :vazio="empresa && !unidades.length ? 'Nenhuma unidade com convocação' : 'Buscar unidade'" rotulo="Unidade"
            @update:model-value="adicionar" />
        </label>
        <label>
          <span class="fraco">Pendentes até o mês</span>
          <input type="month" :value="mes" aria-label="Pendentes até o fim do mês" @change="mudar({ mes: $event.target.value || undefined })" />
        </label>
        <button v-if="empresa && disponiveis.length" type="button" class="fantasma" @click="todas">Todas as unidades</button>
      </div>
      <ul v-if="escolhidas.length" class="chips" aria-label="Unidades escolhidas">
        <li v-for="codigo in escolhidas" :key="codigo">{{ nomeDa(codigo) }}
          <button type="button" class="x" :aria-label="`Tirar ${nomeDa(codigo)}`" @click="remover(codigo)">×</button></li>
      </ul>
    </section>

    <p v-if="carregando && !dados" class="fraco bloco">Carregando…</p>

    <template v-if="dados">
      <div class="duas bloco">
        <!-- B. Prévia -->
        <section class="cartao">
          <h2><span class="passo">2</span> Prévia e e-mails de cada unidade</h2>
          <p v-if="!total" class="vazio">Nenhum funcionário com exame clínico pendente {{ lista.length > 1 ? 'nas unidades escolhidas' : 'nesta unidade' }}.</p>
          <div v-else class="resumo">
            <span><b>{{ total }}</b> funcionário(s)</span>
            <span><b>{{ comPendentes.length }}</b> anexo(s)</span>
          </div>

          <article v-for="u in lista" :key="u.codigo" class="unidade">
            <div class="barra-titulo">
              <h3>{{ u.nome }}</h3>
              <button v-if="pode('envio_convocacao', 'exportar')" type="button" class="secundario" :disabled="!u.funcionarios.length || baixando === u.codigo" @click="baixarPdf(u)">
                {{ baixando === u.codigo ? 'Gerando…' : 'Baixar PDF' }}</button>
            </div>
            <p class="fraco">
              <template v-if="u.funcionarios.length">
                {{ u.funcionarios.length }} funcionário(s) · {{ u.funcionarios.length - comComplementares(u) }} só clínico ·
                {{ comComplementares(u) }} clínicos + complementares
              </template>
              <template v-else>Sem exame clínico pendente: não vai anexo desta unidade.</template>
            </p>
            <ul class="chips emails" :aria-label="`E-mails de ${u.nome}`">
              <li v-for="c in u.emails" :key="c.id">{{ c.email }}
                <button v-if="pode('envio_convocacao', 'exclusao')" type="button" class="x" :aria-label="`Desvincular ${c.email}`" @click="desvincular(c)">×</button></li>
              <li v-if="!u.emails.length" class="sem-email">Nenhum e-mail vinculado</li>
            </ul>
            <details v-if="u.funcionarios.length">
              <summary>Ver funcionários</summary>
              <FiltroTabela :linhas="u.funcionarios" :colunas="COLUNAS_FUNCIONARIOS" :minimo="8" v-slot="{ linhas: visiveis }">
                <div class="tabela-rolagem lista">
                  <table class="tabela-azul">
                    <thead><tr><th>Funcionário</th><th>Tipo de exame</th></tr></thead>
                    <tbody>
                      <tr v-for="(f, i) in visiveis" :key="i"><td>{{ f.nome }}</td><td>{{ f.tipo }}</td></tr>
                    </tbody>
                  </table>
                </div>
              </FiltroTabela>
            </details>
          </article>

          <div v-if="pode('envio_convocacao', 'inclusao')" class="vincular">
            <label>Vincular e-mail {{ lista.length > 1 ? 'às unidades escolhidas' : 'à unidade' }}
              <span class="linha">
                <input v-model="novoEmail" type="email" inputmode="email" autocomplete="off" placeholder="e-mail do responsável"
                       @keydown.enter.prevent="novoEmail.trim() && vincular()" />
                <button type="button" class="secundario" :disabled="!novoEmail.trim() || vinculando" @click="vincular">
                  {{ vinculando ? 'Salvando…' : 'Vincular' }}</button>
              </span>
            </label>
            <p v-if="erroVinculo" class="erro" role="alert">{{ erroVinculo }}</p>
          </div>

          <p class="nota">O PDF leva só: código da empresa, empresa, unidade do funcionário, CNPJ, nome, CPF (buscado no SOC na hora)
            e tipo de exame. Datas, situação e ajustes da equipe não vão para a unidade.</p>
        </section>

        <!-- C. E-mail -->
        <section class="cartao email">
          <h2><span class="passo">3</span> E-mail</h2>
          <label>De
            <input :value="base.remetente || 'E-mail da Medicina e Segurança do Trabalho '" readonly class="fixo" />
          </label>
          <label>Para
            <input v-model="email.destinatarios" type="text" inputmode="email" autocomplete="off"
                   placeholder="vem dos e-mails vinculados às unidades (vários: separe por vírgula)" />
          </label>
          <label>Assunto <input v-model="email.assunto" type="text" maxlength="255" /></label>
          <label>Mensagem <textarea v-model="email.corpo" rows="11" /></label>
          <div class="anexo" v-if="total">📎 {{ comPendentes.length }} PDF(s) · {{ total }} funcionário(s)</div>
          <p v-if="erroEnvio" class="erro" role="alert">{{ erroEnvio }}</p>
          <p v-if="enviado" class="sucesso" role="status">{{ enviado }}</p>
          <div class="acoes">
            <span v-if="!sessao.enviar_email" class="fraco">Seu cadastro não está liberado para enviar e-mails.</span>
            <template v-else>
              <span v-if="!base.configurado" class="fraco">Envio indisponível no momento.</span>
              <button type="button" class="primario" :disabled="!podeEnviar" @click="enviar">
                {{ enviando ? 'Enviando…' : 'Enviar e-mail' }}</button>
            </template>
          </div>
        </section>
      </div>

      <section v-if="dados.envios.length" class="cartao bloco">
        <h2>Envios anteriores {{ lista.length > 1 ? 'destas unidades' : 'desta unidade' }}</h2>
        <FiltroTabela :linhas="dados.envios" :colunas="COLUNAS_ENVIOS" v-slot="{ linhas: visiveis }">
          <div class="tabela-rolagem">
            <table class="tabela-azul">
              <thead><tr><th>Quando</th><th>Unidade</th><th>Por</th><th>Para</th><th>Funcionários</th><th>Resultado</th></tr></thead>
              <tbody>
                <tr v-for="(e, i) in visiveis" :key="i">
                  <td class="numero">{{ dataBr(e.em.slice(0, 10)) }} {{ e.em.slice(11, 16) }}</td>
                  <td>{{ e.unidade }}</td>
                  <td>{{ e.por }}</td>
                  <td>{{ e.destinatarios }}</td>
                  <td class="numero">{{ e.funcionarios }}</td>
                  <td><span v-if="e.sucesso" class="ok">Enviado</span><span v-else class="erro" :title="e.erro">Falhou</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </FiltroTabela>
      </section>
    </template>
  </main>
</template>

<style scoped>
.cabecalho { margin-bottom: 16px; }
.bloco { margin-top: 16px; }
h2 { display: flex; align-items: center; gap: 8px; }
h3 { margin: 0; font-size: 14px; }
.passo { display: inline-grid; place-items: center; width: 22px; height: 22px; border-radius: 99px; background: var(--marca);
  color: #fff; font-size: 12px; font-weight: 700; }
.aviso { background: var(--fundo-fff8e6); border-color: var(--borda-f3d79a); color: var(--texto-6b4a00); font-size: 13.5px; margin: 0; }
.filtros { display: flex; gap: 12px; flex-wrap: wrap; align-items: flex-end; margin-top: 10px; }
.filtros label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; list-style: none; margin: 10px 0 0; padding: 0; }
.chips li { display: inline-flex; align-items: center; gap: 4px; background: var(--apoio-fundo); color: var(--texto-apoio); border-radius: 99px;
  padding: 3px 4px 3px 10px; font-size: 12.5px; font-weight: 600; }
.chips li.sem-email { background: none; color: var(--texto-2); font-weight: 400; padding-left: 0; }
.chips .x { border: 0; background: none; cursor: pointer; font-size: 15px; line-height: 1; padding: 0 6px; color: inherit; }
.duas { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; align-items: start; }
@media (max-width: 1100px) { .duas { grid-template-columns: 1fr; } }
.barra-titulo { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.unidade { border-top: 1px solid var(--borda); padding: 12px 0; }
.unidade p { margin: 4px 0 0; font-size: 13px; }
.unidade summary { cursor: pointer; font-size: 13px; color: var(--destaque); margin-top: 8px; }
button.secundario { background: var(--superficie); color: var(--destaque); border-color: var(--destaque); font-weight: 600; }
.resumo { display: flex; gap: 16px; flex-wrap: wrap; font-size: 13px; color: var(--texto-2); margin: 8px 0; }
.resumo b { color: var(--texto); }
.lista { max-height: 320px; overflow-y: auto; }
.tabela-azul td { font-size: 13px; }
.vazio { background: var(--superficie-2); border-radius: 10px; padding: 12px; font-size: 13px; color: var(--texto-2); }
.vincular { border-top: 1px solid var(--borda); padding-top: 12px; }
.vincular label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; font-weight: 600; }
.vincular .linha { display: flex; gap: 8px; font-weight: 400; }
.vincular input { flex: 1; min-width: 0; }
.nota { font-size: 12px; color: var(--texto-2); margin: 10px 0 0; }
.email { display: flex; flex-direction: column; gap: 10px; }
.email label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; font-weight: 600; }
.email input, .email textarea { width: 100%; box-sizing: border-box; font: inherit; font-weight: 400; }
.email textarea { resize: vertical; padding: 8px 10px; border: 1px solid var(--borda); border-radius: 8px; line-height: 1.45; }
.fixo { background: var(--superficie-2); color: var(--texto-2); }
.anexo { align-self: flex-start; background: var(--apoio-fundo); color: var(--texto-apoio); border-radius: 8px; padding: 5px 10px; font-size: 12.5px; font-weight: 600; }
.acoes { display: flex; justify-content: flex-end; align-items: center; gap: 12px; flex-wrap: wrap; }
.sucesso { color: var(--texto-087a08); font-weight: 600; margin: 0; }
.ok { color: var(--texto-087a08); font-weight: 600; }
.erro { margin: 0; }
</style>
