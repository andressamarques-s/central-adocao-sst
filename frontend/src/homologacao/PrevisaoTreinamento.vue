<script setup>
// Marca a data prevista para várias unidades e treinamentos de uma instituição de uma vez
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { api } from '../api.js'
import Autocompletar from '../components/Autocompletar.vue'
import { dataBr, hojeIso } from '../periodo.js'
import { pode } from '../sessao.js'
import Campo from './componentes/Campo.vue'
import FaixaAviso from './componentes/FaixaAviso.vue'
import Icone from './componentes/Icone.vue'
import ListaMarcar from './componentes/ListaMarcar.vue'
import { empresaPorCodigo, mensagemDe, opcoes, useUnidades } from './dados.js'

const form = reactive({ empresa: '', unidades: [], treinamentos: [], instrutor: opcoes.nome, data: '', horario: '', confirmada: false })
const erros = reactive({})
const confirmacao = ref('')
const falha = ref('')
const salvando = ref(false)
const unidades = useUnidades(() => form.empresa)
const opcoesUnidades = computed(() => unidades.value.map((u) => ({ valor: u.codigo, rotulo: u.nome })))

const treinamentos = computed(() => {
  const tipo = empresaPorCodigo(form.empresa)?.tipo
  return opcoes.treinamentos.filter((t) => !tipo || t[tipo] !== 'nao')
    .map((t) => ({ valor: t.id, rotulo: tipo && t[tipo] === 'opcional' ? `${t.nome} (opcional)` : t.nome }))
})
watch(() => opcoes.nome, (nome) => { if (!form.instrutor) form.instrutor = nome })

// O erro de um campo some assim que ele é preenchido
for (const campo of ['empresa', 'unidades', 'treinamentos', 'instrutor', 'data']) {
  watch(() => form[campo], (valor) => { if (valor?.length) erros[campo] = '' }, { deep: true })
}

const abertas = ref([])
const totalAbertas = ref(0)
async function consultar() {
  const { empresa } = form
  try {
    const dados = await api.homPrevisoes({ empresa })
    if (empresa !== form.empresa) return
    abertas.value = dados.previsoes
    totalAbertas.value = dados.total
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
const jaComData = computed(() => (!form.empresa || !form.data ? 0 : abertas.value.filter((p) =>
  form.unidades.includes(p.unidade_codigo) && form.treinamentos.includes(p.treinamento_id) && p.data.slice(0, 4) === form.data.slice(0, 4)).length))
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`

function validar() {
  Object.assign(erros, {
    empresa: form.empresa ? '' : 'Escolha a instituição.',
    unidades: form.unidades.length ? '' : 'Marque pelo menos uma unidade.',
    treinamentos: form.treinamentos.length ? '' : 'Marque pelo menos um treinamento.',
    instrutor: form.instrutor ? '' : 'Escolha quem vai realizar.',
    data: !form.data ? 'Informe a data.' : form.data < hojeIso() ? 'A data não pode ser no passado.' : '',
  })
  return Object.values(erros).every((e) => !e)
}

function textoDoResumo(r) {
  let texto = `${plural(r.salvas, 'previsão salva', 'previsões salvas')}`
  if (r.trocadas) texto += ` (${plural(r.trocadas, 'data trocada', 'datas trocadas')})`
  const puladas = []
  if (r.ja_feitos) puladas.push(`${r.ja_feitos} já ${r.ja_feitos === 1 ? 'feito' : 'feitos'} no ano`)
  if (r.nao_se_aplica) puladas.push(`${r.nao_se_aplica} que não se ${r.nao_se_aplica === 1 ? 'aplica' : 'aplicam'}`)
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
    confirmacao.value = textoDoResumo(await api.homSalvarPrevisoes({ ...form }))
    form.unidades = []
    form.treinamentos = []
    form.data = ''
    form.horario = ''
    form.confirmada = false
    await consultar()
  } catch (e) {
    falha.value = mensagemDe(e)
  } finally {
    salvando.value = false
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }
}

async function excluir(p) {
  if (!window.confirm(`Excluir a previsão de "${p.treinamento}" em ${p.unidade} (${dataBr(p.data)})?`)) return
  falha.value = ''
  try {
    await api.homCancelarPrevisao(p.id)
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

      <section aria-label="Onde e o que será feito">
        <div class="grade">
          <Campo rotulo="Instituição/Associação" :erro="erros.empresa" class="larga">
            <Autocompletar :model-value="form.empresa" :opcoes="opcoes.empresas" vazio="Selecione a instituição" rotulo="Instituição/Associação" limpavel
                           @update:model-value="escolherEmpresa" />
          </Campo>
          <Campo rotulo="Quem vai realizar" :erro="erros.instrutor">
            <Autocompletar v-model="form.instrutor" :opcoes="opcoes.instrutores" vazio="Selecione a pessoa" rotulo="Quem vai realizar" limpavel />
          </Campo>
          <Campo v-slot="{ atributos }" rotulo="Data prevista" :erro="erros.data">
            <input v-bind="atributos" v-model="form.data" type="date" :min="hojeIso()" />
          </Campo>
          <Campo v-slot="{ atributos }" rotulo="Horário (opcional)">
            <input v-bind="atributos" v-model="form.horario" type="time" />
          </Campo>
          <label class="confirmada"><input v-model="form.confirmada" type="checkbox" />A unidade já confirmou a data</label>
        </div>

        <div class="listas">
          <ListaMarcar v-model="form.unidades" titulo="Unidades" todos="Marcar todas" :itens="opcoesUnidades" :erro="erros.unidades"
                       :vazio="form.empresa ? 'Nenhuma unidade encontrada.' : 'Escolha a instituição primeiro.'" />
          <ListaMarcar v-model="form.treinamentos" titulo="Treinamentos" :itens="treinamentos" :erro="erros.treinamentos" />
        </div>
      </section>

      <div class="acoes">
        <p v-if="total" class="resumo">
          <b>{{ plural(form.unidades.length, 'unidade', 'unidades') }} × {{ plural(form.treinamentos.length, 'treinamento', 'treinamentos') }} =
            {{ plural(total, 'previsão', 'previsões') }}.</b>
          <template v-if="jaComData">{{ jaComData === 1 ? ' 1 já tem data, que será trocada.' : ` ${jaComData} já têm data, que será trocada.` }}</template>
        </p>
        <button v-if="pode('registro_treinamento', 'inclusao')" type="submit" class="h-botao primario" :disabled="salvando">
          <Icone nome="ok" :tamanho="16" />{{ salvando ? 'Salvando…' : total ? `Salvar ${plural(total, 'previsão', 'previsões')}` : 'Salvar previsão' }}
        </button>
        <p v-else class="fraco">Seu acesso a esta tela permite apenas consultar.</p>
      </div>
    </form>

    <aside class="h-cartao abertas" aria-labelledby="titulo-abertas">
      <h2 id="titulo-abertas" class="h-titulo"><span class="h-icone"><Icone nome="relogio" /></span>Previsões em aberto</h2>
      <p v-if="!totalAbertas" class="fraco">Nenhuma previsão em aberto.</p>
      <template v-else>
        <p class="fraco contagem">{{ abertas.length < totalAbertas ? `${abertas.length} mais próximas de ${totalAbertas}` : plural(totalAbertas, 'previsão', 'previsões') }}</p>
        <ul>
          <li v-for="p in abertas" :key="p.id">
            <div>
              <b>{{ p.treinamento }}</b>
              <span>{{ p.unidade }}</span>
              <small :class="p.atrasada ? 'atrasada' : 'fraco'">{{ dataBr(p.data) }}<template v-if="p.horario"> às {{ p.horario }}</template> · {{ p.instrutor }}<template v-if="p.confirmada && !p.atrasada"> · agendado</template><template v-if="p.atrasada"> · atrasada</template></small>
            </div>
            <button v-if="pode('registro_treinamento', 'inclusao')" type="button" class="excluir"
                    :aria-label="`Excluir a previsão de ${p.treinamento} em ${p.unidade}`" title="Excluir previsão" @click="excluir(p)">×</button>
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
.grade { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px 16px; }
.larga { grid-column: span 2; }
.confirmada { grid-column: span 3; align-self: end; display: flex; align-items: center; gap: 8px; min-height: 40px; font-size: 13px; }
.proto .confirmada input { width: auto; }
.listas { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin-top: 12px; align-items: start; }
@media (max-width: 760px) { .grade, .listas { grid-template-columns: minmax(0, 1fr); } .larga, .confirmada { grid-column: auto; } }
.acoes { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 12px; padding-top: 12px; }
.resumo { margin: 0 auto 0 0; font-size: 13px; }
.abertas ul { list-style: none; margin: 10px 0 0; padding: 0; max-height: 620px; overflow-y: auto; }
.abertas li { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; padding: 11px 0; border-top: 1px solid var(--borda); font-size: 13px; }
.abertas li div { display: flex; flex-direction: column; gap: 2px; }
.contagem { margin: 10px 0 0; font-size: 12px; }
.excluir { background: none; border: 0; font-size: 18px; line-height: 1; cursor: pointer; color: var(--destaque); padding: 2px 6px; }
.atrasada { color: #b42318; font-weight: 700; }
</style>
