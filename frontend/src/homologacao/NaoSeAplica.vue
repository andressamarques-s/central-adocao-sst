<script setup>
// Marca "não se aplica" para várias unidades e treinamentos de uma instituição de uma vez, e desfaz
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { api } from '../api.js'
import Autocompletar from '../components/Autocompletar.vue'
import { pode } from '../sessao.js'
import Campo from './componentes/Campo.vue'
import FaixaAviso from './componentes/FaixaAviso.vue'
import Icone from './componentes/Icone.vue'
import ListaMarcar from './componentes/ListaMarcar.vue'
import { empresaPorCodigo, mensagemDe, opcoes, useUnidades } from './dados.js'

const form = reactive({ empresa: '', unidades: [], treinamentos: [] })
const erros = reactive({})
const confirmacao = ref('')
const falha = ref('')
const salvando = ref(false)
const unidades = useUnidades(() => form.empresa)
const opcoesUnidades = computed(() => unidades.value.map((u) => ({ valor: u.codigo, rotulo: u.nome })))

const treinamentos = computed(() => {
  const tipo = empresaPorCodigo(form.empresa)?.tipo
  return opcoes.treinamentos.filter((t) => !tipo || t[tipo] !== 'nao').map((t) => ({ valor: t.id, rotulo: t.nome }))
})

// O erro de um campo some assim que ele é preenchido
for (const campo of ['empresa', 'unidades', 'treinamentos']) {
  watch(() => form[campo], (valor) => { if (valor?.length) erros[campo] = '' }, { deep: true })
}

const marcadas = ref([])
const totalMarcadas = ref(0)
async function consultar() {
  const { empresa } = form
  try {
    const dados = await api.homDispensas({ empresa })
    if (empresa !== form.empresa) return
    marcadas.value = dados.dispensas
    totalMarcadas.value = dados.total
  } catch (e) {
    falha.value = mensagemDe(e)
  }
}
function escolherEmpresa(codigo) {
  form.empresa = codigo
  form.unidades = []
  form.treinamentos = []
}
watch(() => form.empresa, consultar, { immediate: true })

const total = computed(() => form.unidades.length * form.treinamentos.length)
const jaMarcadas = computed(() => (!form.empresa ? 0 : marcadas.value.filter((d) =>
  form.unidades.includes(d.unidade_codigo) && form.treinamentos.includes(d.treinamento_id)).length))
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`
const quando = (momento) => (momento ? new Date(momento).toLocaleDateString('pt-BR') : '')

function validar() {
  Object.assign(erros, {
    empresa: form.empresa ? '' : 'Escolha a instituição.',
    unidades: form.unidades.length ? '' : 'Marque pelo menos uma unidade.',
    treinamentos: form.treinamentos.length ? '' : 'Marque pelo menos um treinamento.',
  })
  return Object.values(erros).every((e) => !e)
}

function textoDoResumo(r) {
  const texto = plural(r.salvas, 'marcação salva', 'marcações salvas')
  const puladas = []
  if (r.ja_marcadas) puladas.push(plural(r.ja_marcadas, 'já marcada', 'já marcadas'))
  if (r.ja_feitos) puladas.push(plural(r.ja_feitos, 'já feito no ano', 'já feitos no ano'))
  if (r.do_tipo) puladas.push(`${r.do_tipo} que já não ${r.do_tipo === 1 ? 'vale' : 'valem'} para esse tipo de instituição`)
  return puladas.length ? `${texto}. Ficaram de fora: ${puladas.join(' e ')}.` : `${texto}.`
}

async function salvar() {
  confirmacao.value = ''
  falha.value = ''
  if (!validar()) {
    await nextTick()
    document.querySelector('.proto .h-erro-campo')?.scrollIntoView({ block: 'center' })
    return
  }
  salvando.value = true
  try {
    confirmacao.value = textoDoResumo(await api.homSalvarDispensas({ ...form }))
    form.unidades = []
    form.treinamentos = []
    await consultar()
  } catch (e) {
    falha.value = mensagemDe(e)
  } finally {
    salvando.value = false
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }
}

async function desfazer(d) {
  if (!window.confirm(`Desfazer o "não se aplica" de "${d.treinamento}" em ${d.unidade}?`)) return
  falha.value = ''
  try {
    await api.homDesfazerDispensa(d.id)
    await consultar()
  } catch (e) {
    falha.value = mensagemDe(e)
  }
}
</script>

<template>
  <FaixaAviso v-if="confirmacao" fechavel class="aviso" @fechar="confirmacao = ''">{{ confirmacao }}</FaixaAviso>
  <FaixaAviso v-if="falha" tom="alerta" class="aviso">{{ falha }}</FaixaAviso>

  <div class="colunas">
    <form class="h-cartao formulario" novalidate @submit.prevent="salvar">
      <section><slot /></section>

      <section aria-label="Onde e o que não se aplica">
        <Campo rotulo="Instituição/Associação" :erro="erros.empresa">
          <Autocompletar :model-value="form.empresa" :opcoes="opcoes.empresas" vazio="Selecione a instituição" rotulo="Instituição/Associação" limpavel
                         @update:model-value="escolherEmpresa" />
        </Campo>

        <div class="listas">
          <ListaMarcar v-model="form.unidades" titulo="Unidades" todos="Marcar todas" :itens="opcoesUnidades" :erro="erros.unidades"
                       :vazio="form.empresa ? 'Nenhuma unidade encontrada.' : 'Escolha a instituição primeiro.'" />
          <ListaMarcar v-model="form.treinamentos" titulo="Treinamentos" :itens="treinamentos" :erro="erros.treinamentos" />
        </div>
      </section>

      <div class="acoes">
        <p v-if="total" class="resumo">
          <b>{{ plural(form.unidades.length, 'unidade', 'unidades') }} × {{ plural(form.treinamentos.length, 'treinamento', 'treinamentos') }} =
            {{ plural(total, 'marcação', 'marcações') }}.</b>
          <template v-if="jaMarcadas">{{ jaMarcadas === 1 ? ' 1 já está marcada.' : ` ${jaMarcadas} já estão marcadas.` }}</template>
        </p>
        <button v-if="pode('registro_treinamento', 'inclusao')" type="submit" class="h-botao primario" :disabled="salvando">
          <Icone nome="ok" :tamanho="16" />{{ salvando ? 'Salvando…' : 'Marcar como "não se aplica"' }}
        </button>
        <p v-else class="fraco">Seu acesso a esta tela permite apenas consultar.</p>
      </div>
    </form>

    <aside class="h-cartao marcadas" aria-labelledby="titulo-marcadas">
      <h2 id="titulo-marcadas" class="h-titulo"><span class="h-icone"><Icone nome="relogio" /></span>Não se aplicam</h2>
      <p v-if="!totalMarcadas" class="fraco">Nada marcado.</p>
      <template v-else>
        <p class="fraco contagem">{{ marcadas.length < totalMarcadas ? `${marcadas.length} últimas de ${totalMarcadas}` : plural(totalMarcadas, 'marcação', 'marcações') }}</p>
        <ul>
          <li v-for="d in marcadas" :key="d.id">
            <div>
              <b>{{ d.treinamento }}</b>
              <span>{{ d.unidade }}</span>
              <small v-if="d.marcado_em" class="fraco">{{ quando(d.marcado_em) }}<template v-if="d.marcado_por"> · {{ d.marcado_por }}</template></small>
            </div>
            <button v-if="pode('registro_treinamento', 'inclusao')" type="button" class="desfazer"
                    :aria-label="`Desfazer o não se aplica de ${d.treinamento} em ${d.unidade}`" @click="desfazer(d)">Desfazer</button>
          </li>
        </ul>
      </template>
    </aside>
  </div>
</template>

<style scoped>
.aviso { margin-bottom: 18px; }
.colunas { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 18px; align-items: start; }
@media (max-width: 1180px) { .colunas { grid-template-columns: minmax(0, 1fr); } }
.formulario { display: flex; flex-direction: column; padding-top: 6px; padding-bottom: 18px; }
.formulario section { padding: 10px 0 12px; border-bottom: 1px solid var(--borda); }
.listas { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin-top: 12px; align-items: start; }
@media (max-width: 760px) { .listas { grid-template-columns: minmax(0, 1fr); } }
.acoes { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 12px; padding-top: 12px; }
.resumo { margin: 0 auto 0 0; font-size: 13px; }
.marcadas ul { list-style: none; margin: 10px 0 0; padding: 0; max-height: 620px; overflow-y: auto; }
.marcadas li { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; padding: 11px 0; border-top: 1px solid var(--borda); font-size: 13px; }
.marcadas li div { display: flex; flex-direction: column; gap: 2px; }
.contagem { margin: 10px 0 0; font-size: 12px; }
.desfazer { background: none; border: 0; padding: 2px 4px; color: var(--destaque); font-weight: 700; font-size: 12px; cursor: pointer; }
</style>
