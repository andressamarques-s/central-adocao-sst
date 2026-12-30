<script setup>
// Cadastro dos cursos da certificação e dos layouts (PDF/PNG/JPG) de cada um. Normalmente o layout só muda a assinatura.
import { nextTick, onMounted, reactive, ref } from 'vue'
import { api } from '../api.js'
import { pode } from '../sessao.js'

const cursos = ref({})
const tipos = ref({})
const erro = ref('')
const ocupado = ref(false)
const novo = reactive({ titulo: '', tipo: 'padrao' })
const edicao = reactive({})   // chave -> { titulo, tipo }
const anexo = reactive({})    // chave -> { nome, arquivo }
const campos = {}             // chave -> input de arquivo (para limpar depois de anexar)
const versao = ref(0)         // muda a cada alteração: recarrega as miniaturas
const decl = reactive({})     // "chave:id" (ou "chave:novo") -> { nome, texto, nome_curso, artigo, arquivo }: modelo de declaração em edição
const camposDecl = {}         // "chave:id" -> input do PDF do modelo
const chaveDecl = (chave, id) => `${chave}:${id || 'novo'}`
// formulários de declaração do curso: um por modelo existente e mais um, vazio, para criar outro
const modelosDe = (c) => [...c.declaracoes, { id: '' }]
const textoExemplo = ref('')
const abertos = reactive({})  // chave -> curso expandido (sanfona; começam todos fechados)
const sucesso = ref('')       // aviso temporário de ação concluída
const destaque = ref('')      // curso recém-criado (borda colorida por alguns segundos)
let tempoAviso = null

async function carregar() {
  const dados = await api.cursosCertificacao()
  cursos.value = dados.cursos
  tipos.value = dados.tipos
  textoExemplo.value = dados.texto_exemplo
  for (const [chave, c] of Object.entries(dados.cursos)) {
    edicao[chave] = { titulo: c.titulo, tipo: c.tipo }
    anexo[chave] ??= { nome: '', arquivo: null }
    // não perde o que está sendo digitado em outro modelo: só (re)preenche o que ainda não foi aberto
    for (const d of c.declaracoes) {
      decl[chaveDecl(chave, d.id)] ??= { nome: d.nome, texto: d.texto, nome_curso: d.nome_curso || '', artigo: d.artigo || 'o', arquivo: null }
    }
    decl[chaveDecl(chave, '')] ??= { nome: '', texto: dados.texto_exemplo, nome_curso: '', artigo: 'o', arquivo: null }
  }
  versao.value++
}

onMounted(() => executar(carregar))

function avisar(texto) {
  sucesso.value = texto
  clearTimeout(tempoAviso)
  tempoAviso = setTimeout(() => { sucesso.value = '' }, 3500)
}

// Toda ação passa por aqui: bloqueia cliques repetidos, mostra o erro e recarrega a lista
async function executar(acao, { recarregar = false, ok = '' } = {}) {
  erro.value = ''
  ocupado.value = true
  try {
    await acao()
    if (recarregar) await carregar()
    if (ok) avisar(ok)
  } catch (e) {
    erro.value = e.message
  } finally {
    ocupado.value = false
  }
}

const cadastrar = () => executar(async () => {
  const { chave } = await api.criarCurso({ titulo: novo.titulo, tipo: novo.tipo })
  novo.titulo = ''
  await carregar()
  abertos[chave] = true  // o curso novo já nasce expandido, para anexar layout e declaração
  destaque.value = chave
  await nextTick()
  document.getElementById(`curso-${chave}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  setTimeout(() => { if (destaque.value === chave) destaque.value = '' }, 3000)
}, { ok: 'Curso cadastrado com sucesso!' })

const salvar = (chave) => executar(() => api.editarCurso(chave, edicao[chave]), { recarregar: true, ok: 'Curso salvo.' })

const excluirCurso = (chave) => {
  if (confirm('Excluir o curso e seus layouts?')) executar(() => api.excluirCurso(chave), { recarregar: true, ok: 'Curso excluído.' })
}

const excluirLayout = (chave, id) => {
  if (confirm('Remover este layout?')) executar(() => api.excluirLayout(chave, id), { recarregar: true, ok: 'Layout removido.' })
}

const salvarDeclaracao = (chave, id) => executar(async () => {
  const k = chaveDecl(chave, id)
  const d = decl[k]
  const form = new FormData()
  form.append('nome', d.nome)
  form.append('texto', d.texto)
  form.append('nome_curso', d.nome_curso)
  form.append('artigo', d.artigo)
  if (d.arquivo) form.append('arquivo', d.arquivo)
  await api.salvarModeloDeclaracao(chave, id, form)
  delete decl[k]  // volta a ler do que foi gravado
  if (camposDecl[k]) camposDecl[k].value = ''
}, { recarregar: true, ok: 'Modelo de declaração salvo.' })

const removerDeclaracao = (chave, id) => {
  if (!confirm('Remover este modelo de declaração?')) return
  executar(async () => {
    await api.excluirModeloDeclaracao(chave, id)
    delete decl[chaveDecl(chave, id)]
  }, { recarregar: true, ok: 'Modelo de declaração removido.' })
}

const anexar = (chave) => executar(async () => {
  const a = anexo[chave]
  if (!a.arquivo) throw new Error('Selecione o arquivo do layout.')
  const form = new FormData()
  form.append('nome', a.nome)
  form.append('arquivo', a.arquivo)
  await api.anexarLayout(chave, form)
  anexo[chave] = { nome: '', arquivo: null }
  if (campos[chave]) campos[chave].value = ''
}, { recarregar: true, ok: 'Layout anexado.' })
</script>

<template>
  <main class="pagina">
    <h1>Cursos e layouts</h1>
    <p class="subtitulo">Cadastre cursos e anexe um ou mais layouts (PDF, PNG ou JPG) a cada um.</p>
    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-if="sucesso" class="aviso-ok" role="status">✓ {{ sucesso }}</p>

    <section v-if="pode('certificacao', 'inclusao')" class="cartao">
      <h2>Novo curso</h2>
      <form class="linha" @submit.prevent="cadastrar">
        <input v-model="novo.titulo" class="grande" placeholder="Nome do curso (ex.: NR 10 - Segurança em Eletricidade)" required aria-label="Nome do curso" />
        <select v-model="novo.tipo" aria-label="Tipo">
          <option v-for="(rotulo, chave) in tipos" :key="chave" :value="chave">{{ rotulo }}</option>
        </select>
        <button type="submit" class="primario" :disabled="ocupado">Cadastrar</button>
      </form>
    </section>

    <section v-for="(c, chave) in cursos" :key="chave" :id="`curso-${chave}`" class="cartao curso" :class="{ novo: destaque === chave }">
      <button type="button" class="cabeca" :aria-expanded="!!abertos[chave]" @click="abertos[chave] = !abertos[chave]">
        <h2>{{ c.titulo }}</h2>
        <span class="resumo">{{ c.layouts.length }} {{ c.layouts.length === 1 ? 'layout' : 'layouts' }}{{ c.declaracoes.length ? ` · ${c.declaracoes.length} ${c.declaracoes.length === 1 ? 'declaração' : 'declarações'}` : '' }}</span>
        <span class="seta" aria-hidden="true">{{ abertos[chave] ? '▴' : '▾' }}</span>
      </button>
      <template v-if="abertos[chave]">
      <form v-if="edicao[chave] && pode('certificacao', 'alteracao')" class="linha" @submit.prevent="salvar(chave)">
        <input v-model="edicao[chave].titulo" class="grande" required aria-label="Nome do curso" />
        <select v-model="edicao[chave].tipo" aria-label="Tipo">
          <option v-for="(rotulo, k) in tipos" :key="k" :value="k">{{ rotulo }}</option>
        </select>
        <button type="submit" :disabled="ocupado">Salvar</button>
      </form>

      <h3>Layouts vinculados</h3>
      <div class="layouts">
        <figure v-for="l in c.layouts" :key="l.id" class="lay">
          <img :src="`${api.urlPreviaLayout(chave, l.id)}?v=${versao}`" alt="" loading="lazy" />
          <figcaption>{{ l.nome }}</figcaption>
          <button v-if="pode('certificacao', 'exclusao')" type="button" class="perigo" :disabled="ocupado" @click="excluirLayout(chave, l.id)">Remover</button>
        </figure>
        <span v-if="!c.layouts.length" class="fraco">Nenhum layout ainda.</span>
      </div>

      <h3 v-if="pode('certificacao', 'inclusao')">Adicionar layout</h3>
      <form v-if="anexo[chave] && pode('certificacao', 'inclusao')" class="linha" @submit.prevent="anexar(chave)">
        <input v-model="anexo[chave].nome" placeholder="Responsável / identificação da assinatura" aria-label="Identificação do layout" />
        <input :ref="(el) => { campos[chave] = el }" type="file" accept=".pdf,.png,.jpg,.jpeg" required aria-label="Arquivo do layout"
               @change="anexo[chave].arquivo = $event.target.files[0] || null" />
        <button type="submit" :disabled="ocupado">Anexar</button>
      </form>

      <h3>Modelos de declaração</h3>
      <p class="nota fraco">Um modelo por assinatura: cada um tem o seu PDF, nome e texto. Na hora de emitir, escolha qual usar.</p>
      <template v-for="m in modelosDe(c)" :key="m.id || 'novo'">
      <div v-if="decl[chaveDecl(chave, m.id)] && (m.id || pode('certificacao', 'inclusao'))" class="decl">
        <figure v-if="m.id" class="lay">
          <img :src="`${api.urlPreviaDeclaracao(chave, m.id)}?v=${versao}`" alt="" loading="lazy" />
          <figcaption>{{ m.nome }}</figcaption>
        </figure>
        <form class="colunar" @submit.prevent="salvarDeclaracao(chave, m.id)">
          <strong>{{ m.id ? `Modelo: ${m.nome}` : 'Novo modelo de declaração' }}</strong>
          <label>Nome do modelo <small>(ex.: quem assina)</small>
            <input v-model="decl[chaveDecl(chave, m.id)].nome" placeholder="Ex.: Ana e Bruno" required />
          </label>
          <label>PDF do modelo <small>{{ m.id ? '(deixe vazio para manter o atual)' : '' }}</small>
            <input :ref="(el) => { camposDecl[chaveDecl(chave, m.id)] = el }" type="file" accept=".pdf" :required="!m.id"
                   @change="decl[chaveDecl(chave, m.id)].arquivo = $event.target.files[0] || null" />
          </label>
          <p class="nota fraco">No PDF, deixe um parágrafo com a palavra DECLARA e uma linha “Cidade Exemplo - UF …” acima das assinaturas.
            São aceitos dois formatos:</p>
          <ul class="nota fraco formatos">
            <li><b>Tudo na 1ª página</b> (parágrafo, data e assinaturas): só ela é usada. Uma tabela já preenchida é apagada e o
              sistema desenha a tabela de colaboradores.</li>
            <li><b>Assinaturas em outra página:</b> a 1ª tem o parágrafo e a tabela de nome/CPF, cujo número de linhas define quantas
              pessoas cabem por página. A página das assinaturas precisa ter o parágrafo e a linha da data, e vai uma vez no fim.</li>
          </ul>
          <div class="linha">
            <label>Nome do curso na declaração
              <input v-model="decl[chaveDecl(chave, m.id)].nome_curso" placeholder="Ex.: BRIGADA DE INCÊNDIO - BÁSICO" />
            </label>
            <label>Artigo da instituição
              <select v-model="decl[chaveDecl(chave, m.id)].artigo"><option value="o">o</option><option value="a">a</option></select>
            </label>
          </div>
          <label>Texto da declaração
            <textarea v-model="decl[chaveDecl(chave, m.id)].texto" rows="9" required></textarea>
          </label>
          <p class="nota fraco">Campos: {instituicao} {artigo} {curso} {qtd} {qtd_extenso} {horas} {horas_extenso} {quando} (“no dia …” ou
            “no período de … a …”) {periodo}. {qtd?colaborador|colaboradores} e {horas?hora|horas} escolhem singular ou plural.
            &lt;b&gt;…&lt;/b&gt; deixa em negrito.</p>
          <div class="linha">
            <button v-if="!m.id || pode('certificacao', 'alteracao')" type="submit" :disabled="ocupado">{{ m.id ? 'Salvar modelo' : 'Adicionar modelo' }}</button>
            <button type="button" class="fantasma" @click="decl[chaveDecl(chave, m.id)].texto = textoExemplo">Usar texto de exemplo</button>
            <button v-if="m.id && pode('certificacao', 'exclusao')" type="button" class="perigo" :disabled="ocupado" @click="removerDeclaracao(chave, m.id)">Remover modelo</button>
          </div>
        </form>
      </div>
      </template>

      <div v-if="pode('certificacao', 'exclusao')"><button type="button" class="perigo" :disabled="ocupado" @click="excluirCurso(chave)">Excluir curso</button></div>
      </template>
    </section>
  </main>
</template>

<style scoped>
.cartao { margin-top: 14px; max-width: 920px; display: flex; flex-direction: column; gap: 10px; }
.cartao > h2 { margin: 0; }
.cabeca { all: unset; cursor: pointer; display: flex; align-items: center; gap: 12px; width: 100%; box-sizing: border-box; }
.cabeca h2 { margin: 0; flex: 1; font-size: 17px; }
.cabeca:focus-visible { outline: 2px solid var(--destaque); outline-offset: 4px; border-radius: 6px; }
.resumo { font-size: 12px; color: var(--texto-2); }
.seta { color: var(--destaque); }
.curso.novo { border-color: var(--destaque); box-shadow: 0 0 0 3px var(--apoio-fundo); transition: box-shadow .3s; }
.aviso-ok { position: fixed; top: 16px; right: 16px; z-index: 50; margin: 0; padding: 10px 16px; border-radius: 10px; background: var(--fundo-e5f5e5); color: var(--texto-087a08); font-weight: 600; font-size: 14px; box-shadow: 0 4px 14px rgba(0,0,0,.15); }
.linha { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
.linha .grande { flex: 3 1 280px; }
.linha input:not(.grande) { flex: 1 1 200px; }
.layouts { display: flex; gap: 14px; flex-wrap: wrap; }
.lay { margin: 0; width: 170px; display: flex; flex-direction: column; gap: 6px; font-size: 12px; }
.lay img { width: 100%; border: 1px solid var(--borda); border-radius: 6px; background: var(--superficie-2); aspect-ratio: 16 / 9; object-fit: contain; }
.lay figcaption { color: var(--texto-2); }
.decl { display: flex; gap: 16px; flex-wrap: wrap; align-items: flex-start; }
.decl .lay { width: 120px; }
.decl .lay img { aspect-ratio: 1 / 1.414; }
.colunar { flex: 1 1 420px; display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.colunar label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; font-weight: 600; }
.colunar label small { font-weight: 400; color: var(--texto-fraco); }
.colunar label input, .colunar label select, .colunar textarea { font-weight: 400; width: 100%; }
.colunar textarea { font: inherit; border: 1px solid var(--eixo); border-radius: 8px; padding: 8px 10px; resize: vertical; }
.colunar .linha { align-items: center; }
.colunar .nota { margin: 0; font-size: 12px; }
.colunar .formatos { padding-left: 18px; display: flex; flex-direction: column; gap: 4px; }
button.perigo { color: var(--erro); border-color: var(--erro); background: transparent; }
button:disabled { opacity: .6; cursor: progress; }
</style>
