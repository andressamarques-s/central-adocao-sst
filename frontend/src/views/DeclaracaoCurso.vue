<script setup>
// Declaração de curso: cada curso tem o seu modelo (arte, título e texto), cadastrado em "Cursos e layouts".
// A tabela de colaboradores usa as linhas do modelo (ex.: 6 ou 15 por página); acima disso, mais páginas.
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { api, salvarArquivo } from '../api.js'
import { pode } from '../sessao.js'

const cursos = ref({})
const instituicaoPadrao = ref('')  // só de exemplo no campo; se ficar vazio, o servidor usa esta
const carregando = ref(true)
const form = reactive({ curso: '', modelo: '', instituicao: '', artigo: 'o', nome_curso: '', data_inicio: '', data_fim: '', horas: '', data_emissao: '' })
const pessoas = ref(Array.from({ length: 6 }, () => ({ nome: '', cpf: '' })))
const arquivoPlanilha = ref(null)
const campoPlanilha = ref(null)
const erro = ref('')
const aviso = ref('')
const emitindo = ref(false)

// Só os cursos que já têm modelo de declaração
const lista = computed(() => Object.entries(cursos.value).filter(([, c]) => c.declaracoes.length))
const modelos = computed(() => cursos.value[form.curso]?.declaracoes || [])
const modelo = computed(() => modelos.value.find((m) => m.id === form.modelo) || modelos.value[0])

onMounted(async () => {
  try {
    const dados = await api.cursosCertificacao()
    cursos.value = dados.cursos
    instituicaoPadrao.value = dados.instituicao_padrao
    form.data_emissao = dados.hoje
    form.curso = lista.value[0]?.[0] || ''
    form.modelo = modelos.value[0]?.id || ''
  } catch (e) {
    erro.value = e.message
  } finally {
    carregando.value = false
  }
})

// Ao trocar de curso, escolhe o 1º modelo dele; ao trocar de modelo, o artigo ("o"/"a") volta ao padrão do modelo e o
// nome do curso fica vazio (usa o do modelo)
watch(() => form.curso, () => { form.modelo = modelos.value[0]?.id || '' })
watch(() => form.modelo, () => {
  form.artigo = modelo.value?.artigo || 'o'
  form.nome_curso = ''
})

function mascaraCpf(pessoa) {
  const d = pessoa.cpf.replace(/\D/g, '').slice(0, 11)
  pessoa.cpf = d.replace(/(\d{3})(\d{3})?(\d{3})?(\d{1,2})?/, (m, a, b, c, dd) =>
    [a, b, c].filter(Boolean).join('.') + (dd ? '-' + dd : ''))
}

function escolherPlanilha(evento) {
  arquivoPlanilha.value = evento.target.files[0] || null
}

async function emitir() {
  erro.value = ''
  aviso.value = ''
  const dados = new FormData()
  for (const [campo, valor] of Object.entries(form)) dados.append(campo, valor ?? '')
  if (arquivoPlanilha.value) {
    dados.append('planilha', arquivoPlanilha.value)
  } else {
    for (const p of pessoas.value) { dados.append('nome', p.nome); dados.append('cpf', p.cpf) }
  }
  emitindo.value = true
  try {
    const resultado = await api.emitirDeclaracao(dados)
    salvarArquivo(resultado)
    aviso.value = `Arquivo gerado: ${resultado.nome}`
  } catch (e) {
    erro.value = e.message
  } finally {
    emitindo.value = false
  }
}
</script>

<template>
  <main class="pagina">
    <h1>Declaração de curso</h1>
    <p class="subtitulo">Escolha o curso; o texto, o título e a tabela de colaboradores são gerados no modelo dele.</p>

    <p v-if="carregando" class="fraco">Carregando…</p>
    <p v-else-if="!lista.length" class="cartao">
      Nenhum curso com modelo de declaração.
      <router-link to="/cursos-layouts">Cadastre o modelo em Cursos e layouts.</router-link>
    </p>

    <form v-else class="cartao formulario" @submit.prevent="emitir">
      <label>Curso
        <select v-model="form.curso" required>
          <option v-for="[chave, c] in lista" :key="chave" :value="chave">{{ c.titulo }}</option>
        </select>
      </label>

      <label v-if="modelos.length > 1">Modelo <small>(assinaturas)</small>
        <select v-model="form.modelo" required>
          <option v-for="m in modelos" :key="m.id" :value="m.id">{{ m.nome }}</option>
        </select>
      </label>

      <label>Nome do curso na declaração
        <input v-model="form.nome_curso" :placeholder="`Ex.: ${modelo?.nome_curso || cursos[form.curso]?.titulo || ''}`" />
      </label>

      <div class="linha instituicao">
        <label>Artigo
          <select v-model="form.artigo">
            <option value="o">o</option>
            <option value="a">a</option>
          </select>
        </label>
        <label>Instituição
          <input v-model="form.instituicao" :placeholder="`Ex.: ${instituicaoPadrao}`" />
        </label>
      </div>

      <div class="linha">
        <label>Data da realização
          <input v-model="form.data_inicio" type="date" required />
        </label>
        <label>Data final
          <input v-model="form.data_fim" type="date" :min="form.data_inicio" />
        </label>
      </div>

      <div class="linha">
        <label>Carga horária <small>(horas)</small>
          <input v-model="form.horas" type="number" min="1" max="999" placeholder="Ex.: 4" required />
        </label>
        <label>Data de emissão
          <input v-model="form.data_emissao" type="date" required />
        </label>
      </div>

      <div class="secao">Colaboradores</div>
      <div class="tabela-rolagem">
        <table class="pessoas">
          <thead><tr><th>Nome</th><th>CPF</th><th></th></tr></thead>
          <tbody>
            <tr v-for="(p, i) in pessoas" :key="i">
              <td><input v-model="p.nome" placeholder="Nome completo" :disabled="!!arquivoPlanilha" aria-label="Nome" /></td>
              <td><input v-model="p.cpf" placeholder="000.000.000-00" inputmode="numeric" maxlength="14" :disabled="!!arquivoPlanilha" aria-label="CPF" @input="mascaraCpf(p)" /></td>
              <td class="x"><button type="button" class="fantasma" title="Remover" aria-label="Remover linha" @click="pessoas.splice(i, 1)">×</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div><button type="button" class="fantasma" @click="pessoas.push({ nome: '', cpf: '' })">+ Adicionar linha</button></div>

      <p class="ou fraco">ou</p>
      <label>Carregar planilha <small>(.xlsx, .xls, .csv ou lista de presença em .pdf)</small>
        <input ref="campoPlanilha" type="file" accept=".xlsx,.xls,.csv,.pdf" @change="escolherPlanilha" />
      </label>
      <p class="nota fraco">Colunas: <b>Nome</b> e <b>CPF</b>. Se enviar planilha, ela substitui as linhas acima.
        Cada página do modelo comporta um número de colaboradores; acima disso, são geradas mais páginas.</p>

      <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
      <p v-else-if="aviso" class="ok" role="status">{{ aviso }}</p>
      <p v-if="!pode('certificacao', 'exportar')" class="fraco">Seu acesso não inclui emitir declaração.</p>
      <div v-else><button type="submit" class="primario" :disabled="emitindo">{{ emitindo ? 'Gerando…' : 'Emitir declaração' }}</button></div>
    </form>
    <p v-if="erro && !lista.length && !carregando" class="erro" role="alert">{{ erro }}</p>
  </main>
</template>

<style scoped>
.formulario { max-width: 720px; display: flex; flex-direction: column; gap: 14px; margin-top: 8px; }
label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; font-weight: 600; color: var(--texto); }
label small { font-weight: 400; color: var(--texto-fraco); }
label input, label select { font-weight: 400; width: 100%; }
.linha { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.linha.instituicao { grid-template-columns: 90px 1fr; }
@media (max-width: 600px) { .linha { grid-template-columns: 1fr; } .linha.instituicao { grid-template-columns: 90px 1fr; } }
.secao { font-size: 12px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--destaque); border-top: 1px solid var(--grade); padding-top: 14px; }
.pessoas input { width: 100%; }
.pessoas th, .pessoas td { padding: 4px 6px; }
.pessoas td.x { width: 36px; text-align: center; }
.ou { margin: 0; text-align: center; }
.nota { margin: 0; font-size: 12px; }
.ok { margin: 0; color: var(--texto-087a08); font-size: 13px; }
button.primario:disabled { opacity: .6; cursor: progress; }
</style>
