<script setup>
import Autocompletar from '../components/Autocompletar.vue'
import FunilPainel from '../components/FunilPainel.vue'
import FiltroTabela from '../components/FiltroTabela.vue'
// Contatos das unidades (só a equipe): quem recebe e responde por cada unidade. Cada pessoa aparece uma vez, com os
// locais como etiquetas; alterar telefone ou e-mail vale para todos os locais. Nada é apagado: contato só se inativa.
// Perfis (vêm da API em `nivel`): leitor consulta e exporta; editor também inclui/altera/inativa; admin também importa.
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { api, NaoAutenticado } from '../api.js'
import { pode } from '../sessao.js'

const nivel = ref('leitor')
const editor = computed(() => nivel.value === 'editor' || nivel.value === 'admin')
const podeIncluir = computed(() => editor.value && pode('contatos', 'inclusao'))
const podeAlterar = computed(() => editor.value && pode('contatos', 'alteracao'))
const podeEditar = computed(() => podeIncluir.value || podeAlterar.value) // abre a ficha do contato
const ehAdmin = computed(() => nivel.value === 'admin')

const opcoes = ref({ unioes: [], associacoes: [], unidades: [], funcoes: [] })
const SEM_FILTRO = { q: '', uniao: '', empresa: '', unidade: '', funcao: '', status: 'ATIVO', tipo: '', multiplos: false }
const filtro = reactive({ ...SEM_FILTRO })
const pagina = ref(1)
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')
const aviso = ref('')

// União > Associação > Unidade: a união é da unidade (uma associação pode ter unidades de uniões diferentes)
const associacoesDa = (uniao) => opcoes.value.associacoes.filter((a) => !uniao
  || opcoes.value.unidades.some((u) => u.empresa_codigo === a.codigo && String(u.uniao_id) === String(uniao)))
const unidadesDa = (empresa, uniao = '') => (empresa
  ? opcoes.value.unidades.filter((u) => u.empresa_codigo === empresa && (!uniao || String(u.uniao_id) === String(uniao))) : [])

function parametros() {
  const p = { page: pagina.value }
  for (const [k, v] of Object.entries(filtro)) if (v !== '' && v !== false) p[k] = v === true ? '1' : v
  return p
}
function semPagina() {
  const { page, ...resto } = parametros()
  return resto
}

async function carregar() {
  carregando.value = true
  erro.value = ''
  try {
    dados.value = await api.contatos(parametros())
    nivel.value = dados.value.nivel
  } catch (e) {
    erro.value = e instanceof NaoAutenticado ? 'Seu perfil não permite ver os contatos.' : e.message
  } finally {
    carregando.value = false
  }
}

let espera
watch(filtro, () => { pagina.value = 1; clearTimeout(espera); espera = setTimeout(carregar, 300) })
watch(pagina, carregar)
function mudarUniao() { filtro.empresa = ''; filtro.unidade = '' }
function mudarEmpresa() { filtro.unidade = '' }

// Filtros nos títulos das colunas (aqui quem filtra é o servidor, porque a lista é paginada)
const filtrando = computed(() => !!(filtro.q || filtro.uniao || filtro.empresa || filtro.unidade || filtro.funcao || filtro.tipo
  || filtro.multiplos || filtro.status !== 'ATIVO'))
// Listas para o campo com busca digitada: o valor vai como texto; o código numérico volta com idDe()
const ops = (lista, chave = 'id') => lista.map((i) => ({ valor: String(i[chave]), rotulo: i.nome }))
const txt = (v) => (v === '' || v == null ? '' : String(v))
const idDe = (v) => (v ? Number(v) : '')
const limparFiltros = () => Object.assign(filtro, SEM_FILTRO)
const limparColuna = (...chaves) => { for (const c of chaves) filtro[c] = SEM_FILTRO[c] }
const COLUNAS_PREVIA = [
  { rotulo: 'Linha', valor: (a) => a.linha, tipo: 'num', semBusca: true },
  { rotulo: 'O que acontece', valor: (a) => ROTULO_ACAO[a.acao], lista: true },
  { rotulo: 'Nome', valor: (a) => a.nome },
  { rotulo: 'E-mail', valor: (a) => a.email },
  { rotulo: 'Unidade', valor: (a) => a.unidade },
  { rotulo: 'Função', valor: (a) => a.funcao },
]

onMounted(async () => {
  try { opcoes.value = await api.contatosOpcoes() } catch (e) { erro.value = e.message }
  carregar()
})

// ---------- formulário (novo e edição) ----------
const modal = ref(null) // { modo: 'novo' | 'editar' }
const form = reactive({ id: null, versao: 1, nome: '', email: '', telefone: '', tipo: 'PESSOAL' })
const alvo = reactive({ uniao: '', empresa: '', unidade_id: '', funcao: '' }) // unidade/função do novo contato ou do local a acrescentar
const pessoa = ref(null)
const historico = ref([])
const salvando = ref(false)
const erroModal = ref('')
const avisosEmail = ref([]) // 409: troca de e-mail aguardando confirmação
const similares = ref([]) // 409: contatos parecidos aguardando decisão
const conflito = ref(false) // 409: alguém alterou antes

function limparAvisos() { erroModal.value = ''; avisosEmail.value = []; similares.value = []; conflito.value = false }
function zerarAlvo() { Object.assign(alvo, { uniao: '', empresa: '', unidade_id: '', funcao: '' }) }

function abrirNovo(linha = null) {
  limparAvisos(); zerarAlvo(); pessoa.value = null; historico.value = []
  Object.assign(form, { id: null, versao: 1, nome: '', email: '', telefone: '', tipo: 'PESSOAL' })
  if (linha) Object.assign(alvo, { empresa: linha.empresa_codigo, unidade_id: linha.unidade_id }) // outro contato na mesma unidade
  modal.value = { modo: 'novo' }
}
async function abrirEditar(p) {
  limparAvisos(); zerarAlvo()
  try {
    const r = await api.contato(p.id)
    aplicarPessoa(r.pessoa)
    historico.value = r.historico
    modal.value = { modo: 'editar' }
  } catch (e) { erro.value = e.message }
}
function aplicarPessoa(p) {
  pessoa.value = p
  Object.assign(form, { id: p.id, versao: p.versao, nome: p.nome, email: p.email, telefone: p.telefone, tipo: p.tipo })
}
function fechar() { modal.value = null; carregar() }

// Trata as respostas 409 da API (regras que pedem decisão do usuário) e mostra as demais como erro
function tratar(e) {
  if (e instanceof NaoAutenticado) { erroModal.value = 'Seu perfil não permite esta ação.'; return }
  if (e.status === 409 && e.dados?.similares) similares.value = e.dados.similares
  else if (e.status === 409 && e.dados?.avisos) avisosEmail.value = e.dados.avisos
  else if (e.status === 409 && e.dados?.versao_atual) { conflito.value = true; erroModal.value = e.message }
  else erroModal.value = e.message
}

async function salvar({ ignorarSimilares = false, confirmarEmail = false } = {}) {
  limparAvisos()
  salvando.value = true
  try {
    if (modal.value.modo === 'novo') {
      const r = await api.incluirContato({ ...form, unidade_id: alvo.unidade_id, funcao: alvo.funcao, ignorar_similares: ignorarSimilares })
      aviso.value = r.mensagem
      fechar()
    } else {
      const r = await api.atualizarContato(form.id, { nome: form.nome, email: form.email, telefone: form.telefone, tipo: form.tipo,
        versao: form.versao, confirmar_troca_email: confirmarEmail })
      aplicarPessoa(r.pessoa)
      aviso.value = r.mensagem
    }
  } catch (e) { tratar(e) } finally { salvando.value = false }
}

async function recarregar() { limparAvisos(); aplicarPessoa((await api.contato(form.id)).pessoa) }

async function acao(fn) {
  limparAvisos()
  try { const r = await fn(); if (r.pessoa) aplicarPessoa(r.pessoa); aviso.value = r.mensagem || '' } catch (e) { tratar(e) }
}
const transferindo = ref(null) // vínculo que está sendo transferido: { v, empresa, unidade_id }
function iniciarTransferencia(v) { transferindo.value = { v, empresa: v.empresa_codigo, unidade_id: '' } }
const transferir = () => acao(async () => {
  const t = transferindo.value
  const r = await api.atualizarVinculo(t.v.id, { versao: t.v.versao, unidade_id: t.unidade_id })
  transferindo.value = null
  historico.value = (await api.contato(form.id)).historico
  return r
})
const statusLocal = (v, status) => acao(() => api.atualizarVinculo(v.id, { versao: v.versao, status }))
const statusContato = (acaoNome) => acao(() => api.statusContato(form.id, acaoNome, form.versao))
const acrescentar = () => acao(async () => {
  const r = await api.adicionarUnidadeContato(form.id, { unidade_id: alvo.unidade_id, funcao: alvo.funcao })
  zerarAlvo()
  return r
})
async function desfazer(item) {
  if (!confirm(`Desfazer esta alteração (${item.campo}: "${item.para}" volta a "${item.de}")?`)) return
  await acao(async () => { const r = await api.desfazerContato(item.id); aplicarPessoa((await api.contato(form.id)).pessoa); historico.value = (await api.contato(form.id)).historico; return r })
}
const podeDesfazer = (h) => ehAdmin.value && pode('contatos', 'alteracao') && h.campo && ['nome', 'telefone', 'tipo', 'funcao', 'status'].includes(h.campo)

// ---------- importar / exportar ----------
const importando = ref(false)
const previa = ref(null) // resposta da importação: { importacao, erros, previa, pode_confirmar }
const confirmarImpacto = ref(false)
const resultadoImport = ref('')

function exportar() { window.location.href = api.urlContatosExportar(semPagina()) }
async function enviarArquivo(evento) {
  const arquivo = evento.target.files[0]
  evento.target.value = ''
  if (!arquivo) return
  erro.value = ''; resultadoImport.value = ''; confirmarImpacto.value = false
  const form = new FormData()
  form.append('arquivo', arquivo)
  try { previa.value = await api.importarContatos(form) } catch (e) { erro.value = e.message }
}
async function confirmarImportacao() {
  try {
    const r = await api.confirmarImportacaoContatos(previa.value.importacao, { confirmar_alto_impacto: confirmarImpacto.value })
    resultadoImport.value = `${r.mensagem} Criados: ${r.resultado.criar} · atualizados: ${r.resultado.atualizar} · sem alteração: ${r.resultado.sem_alteracao}.`
    previa.value = null
    carregar()
  } catch (e) { erro.value = e.status === 409 && e.dados?.avisos ? e.dados.avisos.join(' ') : e.message }
}

const dataHora = (iso) => (iso ? new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }).replace(',', '') : '')

// Selo de status da linha (o contato nesta unidade)
const situacao = (l) => (l.status === 'ATIVO' ? { texto: 'Ativo', classe: 'ok' } : { texto: 'Inativo', classe: 'cr' })

// Inativar/reativar só este local (a pessoa continua nos outros). Nada é apagado.
async function alternarLocal(l) {
  const inativar = l.status === 'ATIVO'
  if (inativar && !confirm(`Inativar ${l.pessoa.nome} em ${l.unidade_nome}? Nada é apagado e dá para reativar depois.`)) return
  erro.value = ''
  try {
    if (!inativar && !l.pessoa.ativa) await api.statusContato(l.pessoa.id, 'reativar', l.pessoa.versao)
    const r = await api.atualizarVinculo(l.id, { versao: l.versao, status: inativar ? 'INATIVO' : 'ATIVO' })
    aviso.value = r.mensagem
    carregar()
  } catch (e) { erro.value = e.message }
}
const iniciais = (nome) => nome.split(/\s+/).filter(Boolean).slice(0, 2).map((x) => x[0].toUpperCase()).join('')
const ROTULO_ACAO = { criar: 'Novo', atualizar: 'Atualiza' }
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <div>
        <h1>Contatos das unidades</h1>
        <p class="subtitulo">
          Quem recebe e responde por cada unidade. Cada pessoa aparece uma vez, com os locais como etiquetas; trocar o telefone
          ou o e-mail vale para todos. Os e-mails ativos são os destinatários nas telas de envio. Nada é apagado: o contato é inativado.
        </p>
      </div>
      <div class="filtros">
        <button v-if="podeIncluir" type="button" class="primario" @click="abrirNovo()">Novo contato</button>
        <button v-if="pode('contatos', 'exportar')" type="button" @click="exportar">Exportar Excel</button>
        <a :href="api.urlContatosModelo" class="botao">Planilha modelo</a>
        <label v-if="ehAdmin && pode('contatos', 'inclusao')" class="botao">Importar planilha<input type="file" accept=".xlsx" hidden @change="enviarArquivo" /></label>
      </div>
    </div>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-if="aviso" class="ok-msg" role="status">{{ aviso }} <button type="button" class="link" @click="aviso = ''">fechar</button></p>
    <p v-if="resultadoImport" class="ok-msg" role="status">{{ resultadoImport }}</p>

    <!-- Importação: prévia obrigatória antes de gravar -->
    <section v-if="previa" class="cartao bloco">
      <h2>Prévia da importação</h2>
      <p>
        {{ previa.previa.total_lidas }} linhas lidas:
        <b>{{ previa.previa.criar }}</b> novas, <b>{{ previa.previa.atualizar }}</b> atualizações,
        {{ previa.previa.sem_alteracao }} sem alteração, <b :class="{ vermelho: previa.erros.length }">{{ previa.erros.length }}</b> com erro.
        <span class="fraco">Nada foi gravado ainda.</span>
      </p>
      <ul v-if="previa.erros.length" class="erros">
        <li v-for="e in previa.erros.slice(0, 50)" :key="e.linha">{{ e.mensagem }}</li>
        <li v-if="previa.erros.length > 50" class="fraco">… e mais {{ previa.erros.length - 50 }} erros.</li>
      </ul>
      <FiltroTabela v-if="previa.previa.amostra.length" :linhas="previa.previa.amostra" :colunas="COLUNAS_PREVIA" v-slot="{ linhas: visiveis }">
        <div class="tabela-rolagem alta">
          <table class="tabela-azul">
            <thead><tr><th>Linha</th><th>O que acontece</th><th>Nome</th><th>E-mail</th><th>Unidade</th><th>Função</th></tr></thead>
            <tbody>
              <tr v-for="a in visiveis" :key="a.linha">
                <td>{{ a.linha }}</td><td>{{ ROTULO_ACAO[a.acao] }}</td><td>{{ a.nome }}</td><td>{{ a.email }}</td><td>{{ a.unidade }}</td><td>{{ a.funcao }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </FiltroTabela>
      <p v-if="previa.previa.alto_impacto" class="aviso-forte" role="alert">
        Atenção: esta importação altera {{ previa.previa.atualizar }} de {{ previa.previa.vinculos_existentes }} vínculos existentes (mais de 20%).
        <label class="marca"><input v-model="confirmarImpacto" type="checkbox" /> Conferi a prévia e quero continuar</label>
      </p>
      <div class="filtros">
        <button type="button" class="primario" :disabled="!previa.pode_confirmar || (previa.previa.alto_impacto && !confirmarImpacto)" @click="confirmarImportacao">Confirmar e gravar</button>
        <button type="button" @click="previa = null">Cancelar</button>
        <span v-if="!previa.pode_confirmar" class="fraco">Corrija as linhas com erro na planilha e envie de novo.</span>
      </div>
    </section>

    <section class="cartao bloco" :class="{ atualizando: carregando }">
      <div class="barra-busca">
        <input v-model="filtro.q" type="search" placeholder="Nome, e-mail ou unidade" aria-label="Nome, e-mail ou unidade" />
        <button v-if="filtrando" type="button" class="limpar-tudo" @click="limparFiltros">Limpar todos os filtros</button>
      </div>
      <div class="cartao-tabela">
      <div v-if="dados" class="barra-resultado">
        <b>{{ dados.total.toLocaleString('pt-BR') }} contato(s) encontrado(s)</b>
        <span>Página {{ dados.pagina }} de {{ dados.paginas }}</span>
      </div>

      <div class="tabela-rolagem">
        <table class="tabela-azul tabela-contatos">
          <thead>
            <tr>
              <th class="c-nome" :class="{ 'fx-ativo': filtro.funcao || filtro.multiplos }">Contato &amp; cargo
                <FunilPainel rotulo="Contato e cargo" :ativo="!!(filtro.funcao || filtro.multiplos)" @limpar="limparColuna('funcao', 'multiplos')">
                  <label><span>Função</span>
                    <Autocompletar :model-value="txt(filtro.funcao)" :opcoes="ops(opcoes.funcoes)" vazio="Todas as funções" rotulo="Função" @update:model-value="(v) => (filtro.funcao = v)" />
                  </label>
                  <label class="marcar"><input v-model="filtro.multiplos" type="checkbox" /> Mais de um local</label>
                </FunilPainel>
              </th>
              <th class="c-com" :class="{ 'fx-ativo': filtro.tipo }">Comunicação
                <FunilPainel rotulo="Comunicação" :ativo="!!filtro.tipo" @limpar="limparColuna('tipo')">
                  <label><span>Tipo</span>
                    <select v-model="filtro.tipo">
                      <option value="">Pessoas e setores</option><option value="PESSOAL">Só e-mails de pessoas</option><option value="GENERICO">Só e-mails de setor</option>
                    </select>
                  </label>
                </FunilPainel>
              </th>
              <th class="c-unidade" :class="{ 'fx-ativo': filtro.uniao || filtro.empresa || filtro.unidade }">Unidade
                <FunilPainel rotulo="Unidade" :ativo="!!(filtro.uniao || filtro.empresa || filtro.unidade)" @limpar="limparColuna('uniao', 'empresa', 'unidade')">
                  <label><span>União</span>
                    <Autocompletar :model-value="txt(filtro.uniao)" :opcoes="ops(opcoes.unioes)" vazio="Todas as uniões" rotulo="União"
                                   @update:model-value="(v) => { filtro.uniao = v; mudarUniao() }" />
                  </label>
                  <label><span>Associação</span>
                    <Autocompletar :model-value="filtro.empresa" :opcoes="associacoesDa(filtro.uniao)" vazio="Todas as associações" rotulo="Associação"
                                   @update:model-value="(v) => { filtro.empresa = v; mudarEmpresa() }" />
                  </label>
                  <label><span>Unidade</span>
                    <Autocompletar :model-value="txt(filtro.unidade)" :opcoes="ops(unidadesDa(filtro.empresa, filtro.uniao))" :desabilitado="!filtro.empresa"
                                   :vazio="filtro.empresa ? 'Todas as unidades' : 'Escolha a associação'" rotulo="Unidade" @update:model-value="(v) => (filtro.unidade = v)" />
                  </label>
                </FunilPainel>
              </th>
              <th class="c-status" :class="{ 'fx-ativo': filtro.status !== 'ATIVO' }">Status
                <FunilPainel rotulo="Status" :ativo="filtro.status !== 'ATIVO'" @limpar="limparColuna('status')">
                  <label><span>Situação</span>
                    <select v-model="filtro.status">
                      <option value="ATIVO">Ativos</option><option value="INATIVO">Com inativos</option><option value="TODOS">Todos</option>
                    </select>
                  </label>
                </FunilPainel>
              </th>
              <th class="c-data">Última atualização</th><th v-if="podeEditar" class="c-acoes centro">Ações</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="l in dados?.resultados || []" :key="l.id" :class="{ apagado: l.status !== 'ATIVO' }">
              <td>
                <div class="contato">
                  <span class="avatar" :class="'av' + (l.pessoa.id % 5)">{{ iniciais(l.pessoa.nome) }}</span>
                  <div>
                    <b>{{ l.pessoa.nome }}</b>
                    <span v-if="l.pessoa.tipo === 'GENERICO'" class="etiqueta" title="E-mail de setor, não de uma pessoa">setor</span>
                    <span v-if="l.outros_locais" class="etiqueta" title="Esta pessoa também responde por outras unidades; editar vale para todas">+{{ l.outros_locais }} local(is)</span>
                    <span class="fraco detalhe">{{ l.funcao }}</span>
                  </div>
                </div>
              </td>
              <td class="com">
                <span class="email">✉ {{ l.pessoa.email }}</span>
                <span class="tel">☎ {{ l.pessoa.telefone || '—' }}</span>
              </td>
              <td><b>{{ l.unidade_nome }}</b><span class="fraco detalhe">{{ l.empresa_nome }}<template v-if="l.uniao"> · {{ l.uniao }}</template></span></td>
              <td><span class="chip" :class="situacao(l).classe">{{ situacao(l).texto }}</span></td>
              <td class="mono data">{{ dataHora(l.atualizado_em) }}<span v-if="l.atualizado_por" class="fraco detalhe">{{ l.atualizado_por }}</span></td>
              <td v-if="podeEditar" class="acoes-linha">
                <button type="button" class="editar" @click="abrirEditar(l.pessoa)">✎ Editar</button>
                <button v-if="podeAlterar" type="button" :class="l.status === 'ATIVO' ? 'inativar' : 'reativar'" @click="alternarLocal(l)">
                  {{ l.status === 'ATIVO' ? '⊘ Inativar' : '↺ Reativar' }}</button>
              </td>
            </tr>
            <tr v-if="dados && !dados.resultados.length"><td :colspan="podeEditar ? 6 : 5" class="fraco">Nenhum contato com esse filtro.</td></tr>
          </tbody>
        </table>
      </div>
      </div>
      <div v-if="dados && dados.paginas > 1" class="paginacao">
        <button type="button" :disabled="pagina <= 1" @click="pagina--">Anterior</button>
        <span class="fraco">Página {{ dados.pagina }} de {{ dados.paginas }}</span>
        <button type="button" :disabled="pagina >= dados.paginas" @click="pagina++">Próxima</button>
      </div>
    </section>

    <!-- Formulário: novo contato e edição -->
    <div v-if="modal" class="fundo" @click.self="fechar">
      <div class="janela" role="dialog" aria-modal="true" :aria-label="modal.modo === 'novo' ? 'Novo contato' : 'Editar contato'">
        <h2>{{ modal.modo === 'novo' ? 'Novo contato da unidade' : 'Editar contato da unidade' }}</h2>
        <p class="fraco sub">{{ modal.modo === 'novo' ? 'Cadastre quem recebe e responde por uma unidade.' : 'Dados cadastrais, e-mail, locais atendidos e histórico.' }}</p>
        <p v-if="erroModal" class="erro" role="alert">
          {{ erroModal }} <button v-if="conflito" type="button" class="link" @click="recarregar">Recarregar</button>
        </p>

        <div v-if="avisosEmail.length" class="aviso-forte" role="alert">
          <b>Confirme a troca de e-mail</b>
          <p v-for="a in avisosEmail" :key="a">{{ a }}</p>
          <button type="button" class="primario" @click="salvar({ confirmarEmail: true })">Entendi, trocar o e-mail</button>
          <button type="button" @click="avisosEmail = []">Cancelar</button>
        </div>
        <div v-if="similares.length" class="aviso-forte" role="alert">
          <b>Já existe contato parecido (mesmo nome ou telefone):</b>
          <p v-for="s in similares" :key="s.id">{{ s.nome }} · {{ s.email }} · {{ s.telefone }}</p>
          <button type="button" class="primario" @click="salvar({ ignorarSimilares: true })">É outra pessoa, cadastrar mesmo assim</button>
          <button type="button" @click="similares = []">Voltar</button>
        </div>

        <h3 class="secao">1. Identificação e comunicação</h3>
        <div class="campos dois">
          <label>Nome completo *<input v-model="form.nome" maxlength="200" placeholder="Ex.: Maria Souza" /></label>
          <label>Cargo / função *
            <input v-if="modal.modo === 'novo'" v-model="alvo.funcao" list="lista-funcoes" placeholder="Escolha ou digite uma nova" />
            <input v-else disabled value="Definida em cada local (abaixo)" />
          </label>
          <label>E-mail institucional *<input v-model="form.email" type="email" placeholder="nome@exemplo.org" />
            <small class="fraco">Destinatário oficial nas convocações, homologações e envios do SOC.</small></label>
          <label>Telefone (WhatsApp)<input v-model="form.telefone" placeholder="(DDD) número" />
            <small class="fraco">Usado para contatos rápidos e alertas de prazos.</small></label>
        </div>
        <div class="tipos" role="radiogroup" aria-label="Este e-mail é de">
          <label class="opcao" :class="{ marcado: form.tipo === 'PESSOAL' }">
            <input v-model="form.tipo" type="radio" value="PESSOAL" /><b>Uma pessoa</b><span>Ex.: maria.souza@…</span></label>
          <label class="opcao" :class="{ marcado: form.tipo === 'GENERICO' }">
            <input v-model="form.tipo" type="radio" value="GENERICO" /><b>Um setor</b><span>Caixa usada por várias pessoas, ex.: rh.abc@… (nome: RH – ABC)</span></label>
        </div>

        <template v-if="modal.modo === 'novo'">
          <h3 class="secao">2. Vínculo e unidade atendida</h3>
          <div class="campos dois">
            <label>União
              <Autocompletar :model-value="txt(alvo.uniao)" :opcoes="ops(opcoes.unioes)" vazio="Todas" rotulo="União"
                             @update:model-value="(v) => { alvo.uniao = v; alvo.empresa = ''; alvo.unidade_id = '' }" /></label>
            <label>Associação (empresa SOC) *
              <Autocompletar :model-value="alvo.empresa" :opcoes="associacoesDa(alvo.uniao)" vazio="Escolha…" rotulo="Associação"
                             @update:model-value="(v) => { alvo.empresa = v; alvo.unidade_id = '' }" /></label>
            <label class="largo">Unidade *
              <Autocompletar :model-value="txt(alvo.unidade_id)" :opcoes="ops(unidadesDa(alvo.empresa, alvo.uniao))" :desabilitado="!alvo.empresa"
                             :vazio="alvo.empresa ? 'Escolha…' : 'Escolha a associação primeiro'" rotulo="Unidade" @update:model-value="(v) => (alvo.unidade_id = idDe(v))" /></label>
          </div>
          <p class="fraco">Para vincular a mais unidades, cadastre e depois use “Acrescentar outra unidade” ao editar o contato.</p>
        </template>

        <template v-else-if="pessoa">
          <h3 class="secao">2. Vínculo e unidades atendidas</h3>
          <ul class="locais">
            <li v-for="v in pessoa.vinculos" :key="v.id" :class="{ inativo: v.status === 'INATIVO' }">
              <span><b>{{ v.unidade_nome }}</b> · {{ v.funcao }} <span class="fraco">({{ v.empresa_nome }})</span></span>
              <span v-if="podeAlterar" class="botoes-local">
                <button type="button" @click="iniciarTransferencia(v)">⇄ Transferir</button>
                <button v-if="v.status === 'ATIVO'" type="button" @click="statusLocal(v, 'INATIVO')">Inativar</button>
                <button v-else type="button" @click="statusLocal(v, 'ATIVO')">Reativar</button>
              </span>
            </li>
          </ul>
          <div v-if="transferindo" class="aviso-forte">
            <b>Transferir {{ form.nome }} de “{{ transferindo.v.unidade_nome }}” para:</b>
            <div class="campos">
              <label>Associação
                <Autocompletar :model-value="transferindo.empresa" :opcoes="opcoes.associacoes" sem-vazio rotulo="Associação"
                               @update:model-value="(v) => v && (transferindo.empresa = v, transferindo.unidade_id = '')" /></label>
              <label>Unidade
                <Autocompletar :model-value="txt(transferindo.unidade_id)" :opcoes="ops(unidadesDa(transferindo.empresa))" vazio="Escolha…" rotulo="Unidade"
                               @update:model-value="(v) => (transferindo.unidade_id = idDe(v))" /></label>
            </div>
            <p class="fraco">O vínculo muda de lugar (função e histórico continuam). O e-mail deixa de ser destinatário da unidade antiga e passa a ser da nova.</p>
            <button type="button" class="primario" :disabled="!transferindo.unidade_id" @click="transferir">Transferir</button>
            <button type="button" @click="transferindo = null">Cancelar</button>
          </div>
          <details v-if="podeIncluir">
            <summary>Acrescentar outra unidade</summary>
            <div class="campos">
              <label>Associação
                <Autocompletar :model-value="alvo.empresa" :opcoes="opcoes.associacoes" vazio="Escolha…" rotulo="Associação"
                               @update:model-value="(v) => { alvo.empresa = v; alvo.unidade_id = '' }" /></label>
              <label>Unidade
                <Autocompletar :model-value="txt(alvo.unidade_id)" :opcoes="ops(unidadesDa(alvo.empresa))" :desabilitado="!alvo.empresa" vazio="Escolha…" rotulo="Unidade"
                               @update:model-value="(v) => (alvo.unidade_id = idDe(v))" /></label>
              <label>Função<input v-model="alvo.funcao" list="lista-funcoes" /></label>
              <button type="button" :disabled="!alvo.unidade_id || !alvo.funcao" @click="acrescentar">Acrescentar</button>
            </div>
          </details>

          <details v-if="historico.length">
            <summary>Histórico ({{ historico.length }})</summary>
            <ul class="historico">
              <li v-for="h in historico" :key="h.id">
                <span class="fraco">{{ dataHora(h.data) }} · {{ h.usuario }}</span> {{ h.acao }}
                <template v-if="h.campo && h.campo !== 'registro completo'"> · {{ h.campo }}: "{{ h.de }}" → "{{ h.para }}"</template>
                <button v-if="podeDesfazer(h)" type="button" class="link" @click="desfazer(h)">desfazer</button>
              </li>
            </ul>
          </details>
        </template>

        <datalist id="lista-funcoes"><option v-for="f in opcoes.funcoes" :key="f.id" :value="f.nome" /></datalist>

        <div class="acoes">
          <button v-if="modal.modo === 'novo' || podeAlterar" type="button" class="primario" :disabled="salvando || (modal.modo === 'novo' && (!alvo.unidade_id || !alvo.funcao))" @click="salvar()">
            {{ modal.modo === 'novo' ? 'Cadastrar' : 'Salvar alterações' }}
          </button>
          <button v-if="podeAlterar && modal.modo === 'editar' && pessoa?.ativa" type="button" @click="statusContato('inativar')">Inativar em todos os locais</button>
          <button v-else-if="podeAlterar && modal.modo === 'editar'" type="button" @click="statusContato('reativar')">Reativar contato</button>
          <button type="button" @click="fechar">Fechar</button>
        </div>
      </div>
    </div>
  </main>
</template>

<style scoped>
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 12px; }
.cabecalho .subtitulo { max-width: 720px; }
.filtros { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
.bloco { margin-top: 16px; }
.atualizando { opacity: .6; transition: opacity .2s; }
.marca { white-space: nowrap; font-size: 13px; display: flex; gap: 6px; align-items: center; }
.botao { display: inline-block; border: 1px solid var(--borda); border-radius: 8px; padding: 6px 12px; cursor: pointer; text-decoration: none; color: inherit; font-size: 14px; }
button.primario { background: var(--marca); color: #fff; border-color: var(--destaque); }
button.link { all: unset; color: var(--destaque); cursor: pointer; text-decoration: underline; font-size: 12px; margin-left: 6px; }
.etiqueta { display: inline-block; margin-left: 6px; font-size: 11px; font-weight: 700; color: var(--texto-5a5a7a); background: var(--fundo-eceef5); border-radius: 99px; padding: 0 7px; }
.detalhe { display: block; font-size: 12px; }
.local { display: inline-block; margin: 2px 4px 2px 0; padding: 2px 8px; font-size: 12px; background: var(--fundo-e8f0fb); border: 1px solid var(--borda-c5d6f0); border-radius: 99px; }
.local i { font-style: normal; color: var(--texto-5a5a7a); }
.local.inativo { opacity: .5; text-decoration: line-through; }
tr.apagado { opacity: .65; }
.chip { display: inline-block; font-size: 12px; font-weight: 700; border-radius: 99px; padding: 2px 10px; border: 1px solid; white-space: nowrap; }
.chip.ok { background: var(--fundo-d9f7e4); color: var(--texto-0a6b2d); border-color: var(--borda-a9e5be); }
.chip.cr { background: var(--fundo-fbe7e7); color: var(--texto-a72b2b); border-color: var(--borda-f3c1c1); }
.chip.am { background: var(--fundo-fff1e0); color: var(--texto-8a4600); border-color: var(--borda-f3cf9f); }
.cartao-tabela { margin-top: 10px; border: 1px solid var(--borda-d5dde8); border-radius: 10px; overflow: hidden; background: var(--superficie); }
.barra-busca { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 8px 0 10px; }
.barra-busca input[type='search'] { width: min(320px, 100%); margin: 0; }
.limpar-tudo { background: none; border: 0; color: var(--destaque); font-size: 12px; font-weight: 600; padding: 3px 6px; }
.barra-resultado { display: flex; justify-content: space-between; align-items: center; background: #0b3d66; color: #fff; padding: 12px 18px; font-size: 14px; }
/* rolagem: horizontal e vertical (barras sempre visíveis), cabeçalho fixo */
.tabela-rolagem { overflow: auto; max-height: 70vh; }
.tabela-rolagem::-webkit-scrollbar { height: 14px; width: 14px; }
.tabela-rolagem::-webkit-scrollbar-track { background: var(--fundo-eef2f7); }
.tabela-rolagem::-webkit-scrollbar-thumb { background: #8aa3bf; border-radius: 8px; border: 3px solid var(--borda-eef2f7); }
.tabela-rolagem::-webkit-scrollbar-thumb:hover { background: #5f7f9f; }
.tabela-contatos { width: 100%; min-width: 1220px; table-layout: fixed; border-collapse: separate; border-spacing: 0; }
.tabela-contatos th { position: sticky; top: 0; z-index: 1; background: #0b3d66; color: #fff; text-transform: uppercase; font-size: 12px; letter-spacing: .05em;
  padding: 14px 16px; text-align: left; line-height: 1.25; border-top: 1px solid rgba(255, 255, 255, .25); }
.tabela-contatos td { vertical-align: middle; padding: 14px 16px; border-bottom: 1px solid var(--borda-e6ebf2); }
.tabela-contatos tbody tr:nth-child(even) { background: var(--fundo-f6f9fc); }
.tabela-contatos tbody tr:hover { background: var(--fundo-eaf3fc); }
/* proporção (a tabela estica até a largura disponível): contato 270 · comunicação 280 · unidade 280 · status 100 · atualização 170 · ações 120 */
.c-nome { width: 270px; } .c-com { width: 280px; } .c-unidade { width: 280px; } .c-status { width: 100px; }
.c-data { width: 170px; } .c-acoes { width: 120px; }
.contato { display: flex; align-items: center; gap: 12px; }
.avatar { flex: none; width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center; font-size: 13px; font-weight: 700; }
.av0 { background: var(--fundo-e0e7ff); color: var(--texto-2f3fa8); } .av1 { background: var(--fundo-cffafe); color: var(--texto-0b6b7a); } .av2 { background: var(--fundo-f3e8ff); color: var(--texto-6b21a8); }
.av3 { background: var(--fundo-fee2e2); color: var(--texto-b42318); } .av4 { background: var(--fundo-fef3c7); color: var(--texto-92400e); }
.com { line-height: 1.7; }
.com span { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.com .email { color: var(--texto-1a73c8); } .com .tel { color: var(--texto-4a5a6c); }
.botoes-local { display: inline-flex; gap: 6px; }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12.5px; }
.data { white-space: nowrap; }
.data .detalhe { font-family: inherit; }
.centro { text-align: center; }
.acoes-linha { display: table-cell; }
.acoes-linha button { display: block; width: 100%; margin: 0 0 5px; padding: 4px 8px; font-size: 13px; text-align: left; white-space: nowrap; }
.acoes-linha .editar { background: #1a73c8; color: #fff; border-color: #1a73c8; }
.acoes-linha .inativar { background: #d93636; color: #fff; border-color: #d93636; }
.acoes-linha .reativar { background: #0a8a3c; color: #fff; border-color: #0a8a3c; }
.acoes-linha .incluir { background: var(--fundo-eef2f7); color: var(--texto-24384f); border-color: var(--borda-c5d2e0); }
.erros { max-height: 160px; overflow: auto; color: var(--texto-a72b2b); font-size: 13px; }
.vermelho { color: var(--texto-a72b2b); }
.ok-msg { color: var(--texto-087a08); }
.aviso-forte { background: var(--fundo-fff1e0); border: 1px solid var(--borda-f3cf9f); color: var(--texto-6b3a00); border-radius: 8px; padding: 10px 12px; margin: 10px 0; }
.aviso-forte p { margin: 4px 0; }
.aviso-forte button { margin-right: 8px; margin-top: 6px; }
.paginacao { display: flex; gap: 12px; align-items: center; justify-content: center; margin-top: 12px; }
.fundo { position: fixed; inset: 0; background: rgba(0, 0, 0, .4); display: flex; align-items: flex-start; justify-content: center; padding: 4vh 12px; overflow: auto; z-index: 50; }
.janela { background: var(--superficie); border-radius: 14px; padding: 24px 28px; width: min(860px, 100%); }
.janela h2 { margin: 0; }
.sub { margin: 2px 0 14px; }
.secao { display: flex; align-items: center; gap: 8px; margin: 20px 0 8px; padding-bottom: 6px; border-bottom: 1px solid var(--borda);
  font-size: 13px; letter-spacing: .05em; text-transform: uppercase; color: var(--texto-12385c); }
.secao::before { content: ''; width: 4px; height: 16px; border-radius: 2px; background: #1a73c8; }
.campos.dois { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 16px; }
.campos .largo { grid-column: 1 / -1; }
.campos label { font-weight: 600; }
.campos small { font-weight: 400; font-size: 12px; }
.tipos { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 10px 0 4px; }
.opcao { display: grid; grid-template-columns: auto 1fr; column-gap: 8px; align-items: center; border: 1px solid var(--borda); border-radius: 10px;
  padding: 10px 12px; cursor: pointer; font-size: 13px; }
.opcao span { grid-column: 2; color: var(--texto-5a6b7e); font-size: 12px; }
.opcao.marcado { border-color: #1a73c8; background: var(--fundo-eaf3fc); }
@media (max-width: 700px) { .campos.dois, .tipos { grid-template-columns: 1fr; } }
.campos { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; margin: 8px 0; }
.campos label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.locais, .historico { list-style: none; padding: 0; margin: 6px 0; }
.locais li { display: flex; justify-content: space-between; gap: 8px; align-items: center; padding: 6px 0; border-bottom: 1px solid var(--borda); }
.locais li.inativo { opacity: .55; }
.historico { max-height: 200px; overflow: auto; font-size: 12px; }
.historico li { padding: 3px 0; }
.acoes { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 14px; }
</style>
