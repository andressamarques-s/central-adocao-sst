<script setup>
// Segunda aba: nota e atividade, nível, atividades por método e o histórico unificado. Toda ação exige a nota.
import { computed, ref } from 'vue'
import { api } from '../api.js'
import { dataBr } from '../periodo.js'
import { pode } from '../sessao.js'
import Campo from './componentes/Campo.vue'
import Chips from './componentes/Chips.vue'
import Icone from './componentes/Icone.vue'
import Selo from './componentes/Selo.vue'
import SeletorCartoes from './componentes/SeletorCartoes.vue'
import { mensagemDe, opcoes } from './dados.js'

const props = defineProps({
  ficha: { type: Object, required: true },
  empresa: { type: String, required: true },
  unidade: { type: String, required: true },
  leitura: { type: Boolean, default: false },  // ficha de ano anterior
})
const emit = defineEmits(['mudou'])
const podeIncluir = computed(() => !props.leitura && pode('ficha_unidade', 'inclusao'))
const podeCancelar = computed(() => !props.leitura && pode('ficha_unidade', 'exclusao'))

const nota = ref('')
const metodo = ref('')
const frente = ref('')
const anexos = ref([]) // arquivos escolhidos
const erro = ref('')
const confirmacao = ref('')
const salvando = ref(false)
const campoNota = ref(null)
const nivel = ref(props.ficha.nivel)

const ICONE_METODO = { 'E-mail': 'email', WhatsApp: 'conversa', 'Ligação': 'ligacao' }
const OPCOES_METODO = computed(() => [{ valor: '', rotulo: 'Só nota' }, ...opcoes.metodos.map((m) => ({ valor: m, rotulo: m }))])
const OPCOES_NIVEL = computed(() => opcoes.niveis.map((n, i) => ({ valor: i + 1, rotulo: `${i + 1}. ${n}` })))

function anexar(evento) {
  erro.value = ''
  for (const arquivo of evento.target.files) {
    if (arquivo.size > 10 * 1024 * 1024) erro.value = `"${arquivo.name}" tem mais de 10 MB.`
    else if (!anexos.value.some((a) => a.name === arquivo.name)) anexos.value.push(arquivo)
  }
  evento.target.value = ''
}

// Confere a nota antes de qualquer ação; feita a ação, limpa o formulário
async function comNota(acao, mensagem, extras = {}) {
  confirmacao.value = ''
  if (!nota.value.trim()) {
    erro.value = 'Escreva a nota antes de continuar.'
    campoNota.value.focus()
    return
  }
  const form = new FormData()
  for (const [chave, valor] of Object.entries({ empresa: props.empresa, unidade: props.unidade, nota: nota.value.trim(), acao, ...extras })) {
    form.append(chave, valor)
  }
  for (const arquivo of anexos.value) form.append('anexos', arquivo)
  salvando.value = true
  try {
    await api.homRegistro(form)
    nota.value = ''
    metodo.value = ''
    frente.value = ''
    anexos.value = []
    erro.value = ''
    confirmacao.value = mensagem
    emit('mudou')
  } catch (e) {
    erro.value = mensagemDe(e)
  } finally {
    salvando.value = false
  }
}
const salvar = () => comNota('nota', metodo.value ? `Atividade por ${metodo.value} registrada.` : 'Nota registrada (não conta como atividade).',
  { metodo: metodo.value, frente: frente.value })
const mudarNivel = () => comNota('nivel', 'Nível alterado.', { valor: nivel.value })

const atividades = computed(() => props.ficha.registros.filter((r) => r.tipo === 'atividade'))
const porMetodo = computed(() => opcoes.metodos.map((m) => ({ metodo: m, total: atividades.value.filter((r) => r.metodo === m).length })))

const FILTROS = [['todos', 'Todos'], ['atividade', 'Atividades'], ['nota', 'Notas'], ['passo', 'Passos'], ['nivel', 'Nível'],
  ['pipeline', 'Pipeline'], ['etapa', 'Etapas antigas']]
const ROTULO = { atividade: 'Atividade', nota: 'Nota', nivel: 'Nível', pipeline: 'Pipeline', etapa: 'Etapa' }
// Cada passo pode dar até três linhas: marcado ou confirmado, dado que sumiu depois e desmarcado
function linhasDoPasso(p) {
  const base = { anexos: [], tipo: 'passo', area_nome: '' }
  const linhas = [{ ...base, id: p.id, chave: `p${p.id}`, data: p.data, hora: p.hora, autor: p.autor, area_nome: p.area_nome, tom: 'ok',
    titulo: `Passo · ${p.frente_nome}`,
    texto: p.origem ? `${p.passo_texto}: confirmado. Encontrado pelo sistema (${p.origem_nome}): ${p.achado}` : `${p.passo_texto}: marcado.` }]
  if (p.sumiu_em) {
    linhas.push({ ...base, id: p.id, chave: `s${p.id}`, data: p.sumiu_em, hora: p.sumiu_hora, autor: 'Sistema', tom: 'pendente',
      titulo: `Alerta · ${p.frente_nome}`, texto: `${p.passo_texto}: não encontrado mais (${p.origem_nome}).` })
  }
  if (p.desmarcado_em) {
    linhas.push({ ...base, id: p.id, chave: `d${p.id}`, data: p.desmarcado_em, hora: p.desmarcado_hora, autor: p.desmarcado_por,
      tom: 'revisao', titulo: `Passo · ${p.frente_nome}`, texto: `${p.passo_texto}: desmarcado.` })
  }
  return linhas
}
const filtro = ref('todos')
const historico = computed(() => [
  ...props.ficha.registros.map((r) => ({ ...r, chave: `r${r.id}`,
    titulo: [r.metodo ? `Atividade · ${r.metodo}` : ROTULO[r.tipo], r.frente_nome].filter(Boolean).join(' · ') })),
  ...props.ficha.passos.flatMap(linhasDoPasso),
  ...props.ficha.etapas.map((e) => ({ id: e.id, chave: `e${e.id}`, tipo: 'etapa', data: e.data, autor: e.autor, area_nome: e.area_nome, anexos: [],
    tom: e.resultado === 'realizado' ? 'ok' : 'pendente',
    titulo: `Etapa · ${e.area_nome} · ${e.resultado === 'realizado' ? 'Realizado' : 'Pendente'}`,
    texto: e.resultado === 'realizado' ? e.observacao : `${e.observacao} Próximo passo: ${e.proximo_passo} (${e.responsavel}).` })),
].filter((r) => filtro.value === 'todos' || r.tipo === filtro.value)
  .sort((a, b) => b.data.localeCompare(a.data) || (b.hora || '').localeCompare(a.hora || '') || b.id - a.id))

async function cancelar(registro) {
  if (!window.confirm(`Cancelar este registro de ${dataBr(registro.data)}?`)) return
  try {
    await api.homCancelarRegistro(registro.id)
    emit('mudou')
  } catch (e) {
    erro.value = mensagemDe(e)
  }
}
</script>

<template>
  <div>
    <!-- um só elemento por fora: a aba é escondida com v-show -->
    <div class="colunas">
      <div class="coluna">
        <section v-if="podeIncluir" class="h-cartao bloco">
          <h2 class="h-titulo"><span class="h-icone"><Icone nome="prancheta" /></span>Nota e atividade</h2>
          <Campo v-slot="{ atributos }" rotulo="Nota (obrigatória em qualquer ação desta aba)" :erro="erro">
            <textarea v-bind="atributos" ref="campoNota" v-model="nota" rows="3" @input="erro = ''; confirmacao = ''"></textarea>
          </Campo>
          <SeletorCartoes v-model="metodo" rotulo="Método (escolher um transforma a nota em atividade)" compacto :opcoes="OPCOES_METODO" />
          <Campo v-slot="{ atributos }" rotulo="Frente">
            <select v-bind="atributos" v-model="frente">
              <option value="">Geral</option>
              <option v-for="f in opcoes.frentes" :key="f.chave" :value="f.chave">{{ f.nome }}</option>
            </select>
          </Campo>
          <div class="anexos">
            <label class="h-botao pequeno anexar"><Icone nome="anexo" :tamanho="14" />Adicionar anexo
              <input type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.doc,.docx,.xls,.xlsx" @change="anexar" />
            </label>
            <Chips :itens="anexos.map((a) => a.name)" @remover="(i) => anexos.splice(i, 1)" />
          </div>
          <button type="button" class="h-botao primario" :disabled="salvando" @click="salvar">{{ metodo ? 'Registrar atividade' : 'Salvar nota' }}</button>
          <p v-if="confirmacao" class="ok" role="status">{{ confirmacao }}</p>
        </section>

        <section class="h-cartao bloco">
          <SeletorCartoes v-if="!leitura" v-model="nivel" class="niveis" rotulo="Nível de acompanhamento" :opcoes="OPCOES_NIVEL" />
          <div class="entre">
            <span class="fraco">{{ leitura ? `Nível em ${ficha.ano}` : 'Atual' }}: {{ ficha.nivel }} – {{ opcoes.niveis[ficha.nivel - 1] }}</span>
            <button v-if="podeIncluir" type="button" class="h-botao" :disabled="salvando || nivel === ficha.nivel" @click="mudarNivel">Alterar nível</button>
          </div>
        </section>
      </div>

      <div class="coluna">
        <section class="h-cartao">
          <h2 class="h-titulo"><span class="h-icone"><Icone nome="conversa" /></span>Atividades por método</h2>
          <dl class="contagens">
            <div v-for="m in porMetodo" :key="m.metodo"><dt><Icone :nome="ICONE_METODO[m.metodo]" :tamanho="14" />{{ m.metodo }}</dt><dd>{{ m.total }}</dd></div>
            <div class="total"><dt>Total</dt><dd>{{ atividades.length }}</dd></div>
          </dl>
        </section>

        <section class="h-cartao">
          <h2 class="h-titulo"><span class="h-icone"><Icone nome="relogio" /></span>Histórico</h2>
          <div class="filtros" role="group" aria-label="Filtrar histórico por tipo">
            <button v-for="[valor, rotulo] in FILTROS" :key="valor" type="button" :aria-pressed="filtro === valor" @click="filtro = valor">{{ rotulo }}</button>
          </div>
          <p v-if="!historico.length" class="fraco">Nada registrado neste filtro.</p>
          <ul v-else class="lista">
            <li v-for="r in historico" :key="r.chave">
              <div class="topo">
                <Selo :tom="r.tom || 'info'">{{ r.titulo }}</Selo>
                <span class="fraco">{{ dataBr(r.data) }}{{ r.hora ? ` às ${r.hora}` : '' }} · {{ r.autor }}<template v-if="r.area_nome && r.tipo !== 'etapa'"> · {{ r.area_nome }}</template></span>
                <button v-if="podeCancelar && r.tipo !== 'etapa' && r.tipo !== 'passo'" type="button" class="cancelar" @click="cancelar(r)">Cancelar</button>
              </div>
              <p>{{ r.texto }}</p>
              <ul v-if="r.anexos.length" class="baixar">
                <li v-for="a in r.anexos" :key="a.id"><a :href="api.urlHomAnexo(a.id)"><Icone nome="anexo" :tamanho="13" />{{ a.nome }}</a></li>
              </ul>
            </li>
          </ul>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.entre { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; }

.colunas { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; align-items: start; }
@media (max-width: 1080px) { .colunas { grid-template-columns: minmax(0, 1fr); } }
.coluna { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.bloco { display: flex; flex-direction: column; gap: 14px; }
.niveis :deep(.opcoes) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.anexos { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.anexar { position: relative; border: 1px dashed var(--eixo); border-radius: 8px; cursor: pointer; color: var(--destaque); }
.anexar:focus-within { outline: 2px solid var(--destaque); outline-offset: 2px; }
.anexar input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
.ok { margin: 0; color: var(--texto-0a6b2d); font-weight: 600; font-size: 13px; }
.contagens { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin: 14px 0 0; text-align: center; }
@media (max-width: 520px) { .contagens { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.contagens div { border: 1px solid var(--borda); border-radius: 12px; padding: 12px 4px; display: flex; flex-direction: column-reverse; gap: 2px; }
.contagens .total { background: var(--marca-fixa); border-color: var(--marca-fixa); color: #fff; }
.contagens .total dt { color: #fff; }
dt { display: flex; align-items: center; justify-content: center; gap: 5px; font-size: 12px; color: var(--texto-fraco); }
dd { margin: 0; font-size: 24px; font-weight: 700; }
.filtros { display: flex; flex-wrap: wrap; gap: 6px; margin: 14px 0 12px; }
.filtros button { font-size: 12px; font-weight: 600; padding: 5px 12px; border-radius: 99px; color: var(--texto-2); }
.filtros button[aria-pressed="true"] { background: var(--marca); border-color: var(--marca); color: #fff; }
.cancelar { margin-left: auto; background: none; border: none; padding: 0; font-size: 12px; color: var(--texto-fraco); text-decoration: underline; }
.baixar { display: flex; flex-wrap: wrap; gap: 8px; list-style: none; margin: 0; padding: 0; }
.lista .baixar li { border: none; padding: 0; }
.baixar a { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; padding: 4px 11px; border-radius: 99px; background: var(--apoio-fundo); overflow-wrap: anywhere; }
.lista { list-style: none; margin: 0; padding: 0; }
.lista li { border-top: 1px solid var(--borda); padding: 12px 0; }
.lista p { margin: 6px 0; }
.topo { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; font-size: 12px; }
</style>
