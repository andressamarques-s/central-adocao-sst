<script setup>
// Certificado Individual (uma pessoa ou planilha) e Certificados Coletivos (instituições): mesma tela, filtra os cursos pelo tipo.
// Os cursos e layouts ficam em backend/certificacao/dados (cadastro em "Cursos e layouts").
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { api, salvarArquivo } from '../api.js'
import { pode } from '../sessao.js'

const props = defineProps({ coletivo: { type: Boolean, default: false } })

const cursos = ref({})
const carregando = ref(true)
const erro = ref('')
const aviso = ref('')
const emitindo = ref(false)
const arquivoPlanilha = ref(null)
const campoPlanilha = ref(null)

const form = reactive({ curso: '', layout: '', nome_curso: '', data_finalizacao: '', data_validade: '', horas: '', local: '', nome: '' })

const lista = computed(() => Object.entries(cursos.value).filter(([, c]) => (c.tipo === 'coletivo') === props.coletivo))
const curso = computed(() => cursos.value[form.curso])
const tipo = computed(() => curso.value?.tipo)

onMounted(async () => {
  try {
    cursos.value = (await api.cursosCertificacao()).cursos
    escolherPrimeiro()
  } catch (e) {
    erro.value = e.message
  } finally {
    carregando.value = false
  }
})

function escolherPrimeiro() {
  form.curso = lista.value[0]?.[0] || ''
}
// Troca entre individual e coletivo (mesmo componente, outra rota)
watch(() => props.coletivo, () => { escolherPrimeiro(); limpar() })

// Ao trocar de curso: layout, nome do curso no certificado, horas e local acompanham o curso
watch(() => form.curso, () => {
  const c = curso.value
  form.layout = c?.layouts?.[0]?.id || ''
  form.nome_curso = ''  // vazio = usa o nome do curso escolhido
  form.horas = ''
  form.local = ''
}, { immediate: true })

// Validade sugerida: um ano depois da finalização
watch(() => form.data_finalizacao, (d) => {
  if (!d) return
  const [a, m, dia] = d.split('-').map(Number)
  const proximo = new Date(a + 1, m - 1, dia)
  if (proximo.getMonth() !== m - 1) proximo.setDate(0)  // 29/02 num ano sem bissexto
  form.data_validade = `${proximo.getFullYear()}-${String(proximo.getMonth() + 1).padStart(2, '0')}-${String(proximo.getDate()).padStart(2, '0')}`
})

function limpar() {
  form.nome = ''
  arquivoPlanilha.value = null
  if (campoPlanilha.value) campoPlanilha.value.value = ''
  erro.value = ''
  aviso.value = ''
}

function escolherPlanilha(evento) {
  arquivoPlanilha.value = evento.target.files[0] || null
}

async function emitir() {
  erro.value = ''
  aviso.value = ''
  if (!form.data_finalizacao && !arquivoPlanilha.value) {
    erro.value = 'Informe a data de finalização.'
    return
  }
  const dados = new FormData()
  for (const [campo, valor] of Object.entries(form)) dados.append(campo, valor ?? '')
  if (arquivoPlanilha.value) dados.append('planilha', arquivoPlanilha.value)
  emitindo.value = true
  try {
    const resultado = await api.emitirCertificado(dados)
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
    <h1>{{ coletivo ? 'Certificados coletivos' : 'Certificado individual' }}</h1>
    <p class="subtitulo">{{ coletivo ? 'Informe a instituição ou carregue uma planilha com várias.' : 'Informe um nome ou carregue uma planilha com vários.' }}</p>

    <p v-if="carregando" class="fraco">Carregando…</p>
    <p v-else-if="!lista.length && !erro" class="cartao">
      Nenhum curso {{ coletivo ? 'coletivo ' : '' }}cadastrado.
      <router-link to="/cursos-layouts">Cadastre um curso{{ coletivo ? ' do tipo Coletivo' : '' }}.</router-link>
    </p>

    <form v-else-if="lista.length" class="cartao formulario" @submit.prevent="emitir">
      <label>Curso
        <select v-model="form.curso" required>
          <option v-for="[chave, c] in lista" :key="chave" :value="chave">{{ c.titulo }}</option>
        </select>
      </label>

      <label>Layout <small>(assinatura do responsável)</small>
        <select v-model="form.layout">
          <option v-for="l in curso?.layouts" :key="l.id" :value="l.id">{{ l.nome }}</option>
          <option v-if="!curso?.layouts?.length" value="">(sem layout cadastrado)</option>
        </select>
      </label>

      <label>Nome do curso no certificado
        <input v-model="form.nome_curso" :placeholder="curso ? `Ex.: ${curso.titulo}` : ''" />
      </label>

      <div class="linha">
        <label>Data de finalização
          <input v-model="form.data_finalizacao" type="date" />
        </label>
        <label>Data de validade <small>(vazio = +1 ano)</small>
          <input v-model="form.data_validade" type="date" />
        </label>
      </div>

      <label>Carga horária <small>{{ tipo === 'coletivo' ? '(horas; “com carga horária de … horas”)' : '(opcional: vale no lugar da impressa no layout; a coluna “Carga horária” da planilha tem prioridade)' }}</small>
        <input v-model="form.horas" type="number" min="1" max="999" :placeholder="tipo === 'coletivo' ? 'Ex.: 3' : 'Ex.: 4'" />
      </label>

      <label v-if="tipo === 'incendio'">Local <small>(“nas dependências do(a)”)</small>
        <input v-model="form.local" placeholder="Ex.: AX1/COLÉGIO EXEMPLO CIDADE X" />
      </label>

      <div class="secao">Quem recebe</div>
      <label>{{ coletivo ? 'Instituição / escola' : 'Nome' }}
        <input v-model="form.nome" :placeholder="coletivo ? 'Ex.: Colégio Exemplo de Viamão' : 'Nome completo'" />
      </label>
      <p class="ou fraco">ou</p>
      <label>Carregar planilha <small>(.xlsx, .xls, .csv ou lista de presença em .pdf)</small>
        <input ref="campoPlanilha" type="file" accept=".xlsx,.xls,.csv,.pdf" @change="escolherPlanilha" />
      </label>
      <p class="nota fraco">Colunas: <b>Nome</b>, Curso, Local, Carga horária, Data de finalização, Data de validade.
        As colunas ausentes usam os campos acima. Datas no formato dd/mm/aaaa (ex.: 02/09/2026). Na lista de presença em PDF, só os nomes são aproveitados:
        o restante se preenche acima. Com várias linhas, o resultado é um arquivo .zip.</p>

      <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
      <p v-else-if="aviso" class="ok" role="status">{{ aviso }}</p>
      <p v-if="!pode('certificacao', 'exportar')" class="fraco">Seu acesso não inclui emitir certificado.</p>
      <div v-else><button type="submit" class="primario" :disabled="emitindo">{{ emitindo ? 'Gerando…' : (coletivo ? 'Emitir certificado coletivo' : 'Emitir certificado') }}</button></div>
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
@media (max-width: 600px) { .linha { grid-template-columns: 1fr; } }
.secao { font-size: 12px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--destaque); border-top: 1px solid var(--grade); padding-top: 14px; }
.ou { margin: 0; text-align: center; }
.nota { margin: 0; font-size: 12px; }
.ok { margin: 0; color: var(--texto-087a08); font-size: 13px; }
button.primario:disabled { opacity: .6; cursor: progress; }
</style>
