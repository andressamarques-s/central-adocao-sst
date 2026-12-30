<script setup>
// Primeira aba: pipeline, as frentes do fluxo entre as equipes (cada passo com o seu papel), os treinamentos como apoio e
// os últimos contatos. O passo de treinamento vem do Registrar treinamento; os outros se marcam aqui. O que o sistema
// encontra sozinho (core/achados.py) espera um "Confirmar"; o que foi confirmado e não é mais encontrado fica em alerta.
import { computed, nextTick, reactive, ref } from 'vue'
import { api } from '../api.js'
import { dataBr } from '../periodo.js'
import { pode, telaLiberada } from '../sessao.js'
import Campo from './componentes/Campo.vue'
import Icone from './componentes/Icone.vue'
import Selo from './componentes/Selo.vue'
import SeletorCartoes from './componentes/SeletorCartoes.vue'
import { mensagemDe, NOME_DO_PAPEL, opcoes, quandoUsou, SITUACAO_USO } from './dados.js'

const props = defineProps({
  ficha: { type: Object, required: true },
  empresa: { type: String, required: true },
  unidade: { type: String, required: true },
  leitura: { type: Boolean, default: false },  // ficha de ano anterior
})
const emit = defineEmits(['mudou', 'historico'])
const podeIncluir = computed(() => !props.leitura && pode('ficha_unidade', 'inclusao'))
const podeCancelar = computed(() => !props.leitura && pode('ficha_unidade', 'exclusao'))
const podeTreinar = computed(() => !props.leitura && telaLiberada('registro_treinamento') && pode('registro_treinamento', 'inclusao'))
const falha = ref('')
const salvando = ref(false)

async function enviar(acao) {
  falha.value = ''
  salvando.value = true
  try {
    await acao()
    emit('mudou')
    return true
  } catch (e) {
    falha.value = mensagemDe(e)
    return false
  } finally {
    salvando.value = false
  }
}
const ondeEsta = () => ({ empresa: props.empresa, unidade: props.unidade })
function formulario(dados) {
  const form = new FormData()
  for (const [chave, valor] of Object.entries({ ...ondeEsta(), ...dados })) form.append(chave, valor)
  return form
}

// ---------------------------------------------------------------- pipeline (mudar de etapa pede uma nota)
const mudanca = reactive({ direcao: 0, nota: '', erro: '' })
function abrirMudanca(direcao) {
  Object.assign(mudanca, { direcao, nota: '', erro: '' })
}
async function confirmarMudanca() {
  if (!mudanca.nota.trim()) { mudanca.erro = 'Escreva a nota.'; return }
  const form = formulario({ nota: mudanca.nota.trim(), acao: mudanca.direcao > 0 ? 'avancar' : 'voltar' })
  if (await enviar(() => api.homRegistro(form))) mudanca.direcao = 0
}

// ---------------------------------------------------------------- passos das frentes
function marcar(frente, passo) {
  enviar(() => api.homPasso({ ...ondeEsta(), frente: frente.chave, passo: passo.chave }))
}
function desmarcar(frente, passo) {
  if (!window.confirm(`Desmarcar "${passo.texto}" em ${frente.nome}?`)) return
  enviar(() => api.homDesmarcarPasso(passo.feito.id))
}
function rever(frente, passo) {
  const pergunta = `${passo.texto}: não encontrado mais (${passo.feito.origem_nome}). Desmarcar o passo?`
  if (window.confirm(pergunta)) enviar(() => api.homDesmarcarPasso(passo.feito.id))
}
// Quem marcou e quando; no confirmado, também de onde veio
function quemFez(p) {
  const f = p.feito
  if (f.origem) return `Confirmado por ${f.autor} · ${f.origem_nome} · ${dataBr(f.data)}`
  return `${f.autor} · ${dataBr(f.data)}`
}

// ---------------------------------------------------------------- contato de uma frente
const contato = reactive({ frente: null, metodo: '', nota: '', erro: '' })
const painelContato = ref(null)
const OPCOES_METODO = computed(() => [...opcoes.metodos.map((m) => ({ valor: m, rotulo: m })), { valor: '', rotulo: 'Só nota' }])
async function abrirContato(frente) {
  Object.assign(contato, { frente, metodo: opcoes.metodos[0] || '', nota: '', erro: '' })
  await nextTick()
  painelContato.value?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  painelContato.value?.querySelector('textarea')?.focus()
}
async function registrarContato() {
  if (!contato.nota.trim()) { contato.erro = 'Escreva a nota.'; return }
  const form = formulario({ nota: contato.nota.trim(), acao: 'nota', metodo: contato.metodo, frente: contato.frente.chave })
  if (await enviar(() => api.homRegistro(form))) contato.frente = null
}

// ---------------------------------------------------------------- treinamentos e últimos contatos
const feitos = computed(() => props.ficha.obrigatorios - props.ficha.faltam.length)
const ultimos = computed(() => props.ficha.registros.filter((r) => r.tipo === 'atividade' || r.tipo === 'nota').slice(0, 3))
</script>

<template>
  <div>
    <section class="h-cartao bloco" aria-labelledby="titulo-pipeline">
      <div class="entre">
        <h2 id="titulo-pipeline" class="h-titulo"><span class="h-icone"><Icone nome="acompanhamento" /></span>Pipeline</h2>
        <div v-if="podeIncluir && !mudanca.direcao" class="botoes">
          <button type="button" class="h-botao" :disabled="salvando || ficha.pipeline === 0" @click="abrirMudanca(-1)">Voltar etapa</button>
          <button type="button" class="h-botao primario" :disabled="salvando || ficha.pipeline >= opcoes.pipeline.length - 1" @click="abrirMudanca(1)">Avançar etapa</button>
        </div>
      </div>
      <ol class="pipeline">
        <li v-for="(p, i) in opcoes.pipeline" :key="p" :class="{ feito: i < ficha.pipeline, atual: i === ficha.pipeline }" :aria-current="i === ficha.pipeline ? 'step' : undefined">
          <span class="bola"><Icone v-if="i < ficha.pipeline" nome="ok" :tamanho="15" /><template v-else>{{ i + 1 }}</template></span>
          <span class="nome-passo">{{ p }}<small v-if="i === ficha.pipeline">etapa atual</small></span>
        </li>
      </ol>
      <form v-if="mudanca.direcao" class="mudanca" novalidate @submit.prevent="confirmarMudanca">
        <Campo v-slot="{ atributos }" :rotulo="`Nota para ${mudanca.direcao > 0 ? 'avançar' : 'voltar'} para ${opcoes.pipeline[ficha.pipeline + mudanca.direcao]}`" :erro="mudanca.erro">
          <textarea v-bind="atributos" v-model="mudanca.nota" rows="2" @input="mudanca.erro = ''"></textarea>
        </Campo>
        <div class="botoes">
          <button type="submit" class="h-botao primario" :disabled="salvando">{{ mudanca.direcao > 0 ? 'Avançar' : 'Voltar' }}</button>
          <button type="button" class="h-botao" @click="mudanca.direcao = 0">Cancelar</button>
        </div>
      </form>
    </section>

    <p v-if="falha" class="h-erro-campo falha" role="alert">{{ falha }}</p>

    <div class="frentes">
      <section v-for="f in ficha.frentes" :key="f.chave" class="h-cartao frente" :aria-label="f.nome">
        <h3 class="h-titulo"><span class="h-icone"><Icone :nome="f.icone" /></span>{{ f.nome }}</h3>
        <p v-if="f.uso && !leitura" class="uso" :class="SITUACAO_USO[f.uso.situacao]?.[1]">
          <span class="ponto"></span><b>{{ SITUACAO_USO[f.uso.situacao]?.[0] }}</b><span class="fraco">{{ quandoUsou(f.uso) }}</span>
        </p>
        <dl v-if="f.plano && !leitura" class="numeros">
          <div><dd>{{ f.plano.acoes }}</dd><dt>ações</dt></div>
          <div><dd>{{ f.plano.abertas }}</dd><dt>abertas</dt></div>
          <div><dd>{{ f.plano.concluidas }}</dd><dt>concluídas</dt></div>
          <div :class="{ atrasadas: f.plano.atrasadas }"><dd>{{ f.plano.atrasadas }}</dd><dt>atrasadas</dt></div>
        </dl>
        <ol class="passos">
          <li v-for="p in f.passos" :key="p.chave" :class="[p.papel, { feito: p.feito && !p.alerta, alerta: p.alerta, achado: !p.feito && p.achado }]">
            <span v-if="p.alerta" class="marca">!</span>
            <button v-else-if="p.feito && !p.feito.automatico && podeCancelar" type="button" class="marca" :disabled="salvando"
                    :aria-label="`Desmarcar ${p.texto}`" @click="desmarcar(f, p)"><Icone nome="ok" :tamanho="13" /></button>
            <span v-else-if="p.feito" class="marca"><Icone nome="ok" :tamanho="13" /></span>
            <span v-else-if="p.achado" class="marca">A</span>
            <router-link v-else-if="p.chave === 'treinada' && podeTreinar" to="/treinamentos/registrar" class="marca"
                         :aria-label="`Registrar treinamento: ${p.texto}`"></router-link>
            <button v-else-if="p.chave !== 'treinada' && podeIncluir" type="button" class="marca" :disabled="salvando"
                    :aria-label="`Marcar ${p.texto} como feito`" @click="marcar(f, p)"></button>
            <span v-else class="marca"></span>
            <div class="conteudo">
              <span class="texto">{{ p.texto }}</span>
              <span class="papel">{{ NOME_DO_PAPEL[p.papel] }}</span>
              <span v-if="p.chave === 'riscos_ghe' && f.riscos && !leitura" class="riscos" :class="{ falta: f.riscos.sem_risco.length }">
                {{ f.riscos.com_risco }} de {{ f.riscos.cargos }} cargos com risco</span>
              <ul v-if="p.chave === 'riscos_ghe' && f.riscos && f.riscos.sem_risco.length && !leitura" class="docs">
                <li v-for="(c, i) in f.riscos.sem_risco.slice(0, 8)" :key="i"><span class="ponto"></span>{{ c.setor }} · {{ c.cargo }}</li>
                <li v-if="f.riscos.sem_risco.length > 8" class="fraco">e mais {{ f.riscos.sem_risco.length - 8 }}</li>
              </ul>
              <ul v-if="p.chave === 'documentos' && f.documentos && !leitura" class="docs">
                <li v-for="d in f.documentos" :key="d.nome" :class="{ ok: d.ok }"><span class="ponto"></span>{{ d.texto }}</li>
              </ul>
              <span v-if="p.feito" class="quem">{{ quemFez(p) }}</span>
              <span v-if="p.alerta" class="linha">
                <span class="quem">Não encontrado mais ({{ p.feito.origem_nome }})</span>
                <button v-if="podeCancelar" type="button" class="h-botao pequeno rever" :disabled="salvando" @click="rever(f, p)">Rever</button>
              </span>
              <span v-else-if="!p.feito && p.achado" class="linha">
                <span class="quem">{{ p.achado.texto }}</span>
                <button v-if="podeIncluir" type="button" class="h-botao pequeno confirmar" :disabled="salvando" @click="marcar(f, p)">Confirmar</button>
              </span>
            </div>
          </li>
        </ol>
        <div v-if="podeIncluir" class="rodape">
          <button type="button" class="h-botao pequeno" @click="abrirContato(f)">Registrar contato</button>
        </div>
      </section>
    </div>

    <form v-if="contato.frente" ref="painelContato" class="h-cartao contato" novalidate @submit.prevent="registrarContato">
      <h2 class="h-titulo"><span class="h-icone"><Icone nome="conversa" /></span>Contato · {{ contato.frente.nome }}</h2>
      <SeletorCartoes v-model="contato.metodo" rotulo="Método" compacto :opcoes="OPCOES_METODO" />
      <Campo v-slot="{ atributos }" rotulo="Nota" :erro="contato.erro">
        <textarea v-bind="atributos" v-model="contato.nota" rows="3" @input="contato.erro = ''"></textarea>
      </Campo>
      <div class="botoes">
        <button type="submit" class="h-botao primario" :disabled="salvando">Registrar</button>
        <button type="button" class="h-botao" @click="contato.frente = null">Cancelar</button>
      </div>
    </form>

    <div class="apoio">
      <section class="h-cartao">
        <div class="entre">
          <h2 class="h-titulo"><span class="h-icone"><Icone nome="livro" /></span>Treinamentos</h2>
          <router-link v-if="podeTreinar" to="/treinamentos/registrar" class="h-botao primario pequeno">Registrar treinamento</router-link>
        </div>
        <template v-if="ficha.obrigatorios">
          <div class="progresso" role="progressbar" aria-label="Treinamentos obrigatórios feitos" aria-valuemin="0"
               :aria-valuemax="ficha.obrigatorios" :aria-valuenow="feitos">
            <span :style="{ width: `${(feitos / ficha.obrigatorios) * 100}%` }" :class="{ completo: !ficha.faltam.length }"></span>
          </div>
          <p class="resumo"><b>{{ feitos }} de {{ ficha.obrigatorios }}</b> obrigatórios<template v-if="ficha.faltam.length"> · falta {{ ficha.faltam.join(', ') }}</template></p>
        </template>
        <p v-else class="fraco resumo">Nenhum treinamento obrigatório para esta unidade.</p>
      </section>

      <section class="h-cartao">
        <div class="entre">
          <h2 class="h-titulo"><span class="h-icone"><Icone nome="relogio" /></span>Últimos contatos</h2>
          <button type="button" class="h-botao pequeno" @click="emit('historico')">Ver histórico completo</button>
        </div>
        <p v-if="!ultimos.length" class="fraco resumo">Nenhum contato registrado nesta unidade.</p>
        <ul v-else class="ultimos">
          <li v-for="r in ultimos" :key="r.id">
            <span class="fraco dia">{{ dataBr(r.data) }}</span>
            <div>
              <div class="topo">
                <Selo v-if="r.frente_nome">{{ r.frente_nome }}</Selo>
                <span class="fraco">{{ r.metodo || 'Nota' }} · {{ r.autor }}</span>
              </div>
              <p>{{ r.texto }}</p>
            </div>
          </li>
        </ul>
      </section>
    </div>
  </div>
</template>

<style scoped>
.bloco { margin-bottom: 16px; }
.entre { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; }
.botoes { display: flex; flex-wrap: wrap; gap: 8px; }
.pipeline { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); list-style: none; margin: 20px 0 0; padding: 0; }
.pipeline li { position: relative; display: flex; flex-direction: column; align-items: center; gap: 8px; text-align: center; font-size: 13px; color: var(--texto-fraco); }
.pipeline li + li::before { content: ''; position: absolute; top: 16px; right: calc(50% + 22px); width: calc(100% - 44px); height: 3px; border-radius: 99px; background: var(--borda); }
.pipeline li.feito + li::before { background: var(--marca); }
.pipeline li.feito { color: var(--texto-2); }
.pipeline li.atual { color: var(--texto); font-weight: 700; }
.nome-passo { display: flex; flex-direction: column; align-items: center; gap: 4px; }
.pipeline small { font-weight: 700; font-size: 11px; color: var(--destaque); background: var(--apoio-fundo); border-radius: 99px; padding: 1px 9px; }
.bola { width: 34px; height: 34px; flex: none; border-radius: 50%; display: grid; place-items: center; font-size: 13px; font-weight: 700;
  border: 2px solid var(--eixo); background: var(--superficie); }
.pipeline .feito .bola { background: var(--marca); border-color: var(--marca); color: #fff; }
.atual .bola { border-color: var(--marca); color: var(--destaque); box-shadow: 0 0 0 5px var(--apoio-fundo); }
@media (max-width: 700px) {
  .pipeline { grid-template-columns: minmax(0, 1fr); gap: 12px; }
  .pipeline li, .nome-passo { flex-direction: row; text-align: left; }
  .pipeline li + li::before { display: none; }
}
.mudanca { display: flex; flex-direction: column; gap: 10px; margin-top: 18px; padding-top: 16px; border-top: 1px solid var(--borda); }
.falha { margin: 0 0 12px; }

.frentes { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; align-items: stretch; }
@media (max-width: 1280px) { .frentes { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 600px) { .frentes { grid-template-columns: minmax(0, 1fr); } }
.frente { display: flex; flex-direction: column; gap: 12px; padding: 16px; }
.frente h3 { font-size: 14px; line-height: 1.25; }
.uso { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin: 0; font-size: 12.5px; }
.ponto { width: 9px; height: 9px; border-radius: 50%; background: var(--borda); }
.uso.ativo .ponto { background: var(--st-ativo); }
.uso.atencao .ponto { background: var(--st-atencao); }
.uso.ocioso .ponto { background: var(--st-ocioso); }
.uso.sem .ponto { background: var(--st-sem); }
.uso.implantacao .ponto { background: var(--apoio); }
.passos { list-style: none; margin: 0; padding: 12px 0 0; border-top: 1px solid var(--borda); display: flex; flex-direction: column; gap: 10px; flex: 1; }
.passos li { display: flex; gap: 9px; align-items: flex-start; }
/* Cor de cada papel, no nome do papel */
li.suporte { --cor: var(--papel-suporte); }
li.tecnico { --cor: var(--papel-tecnico); }
li.analista { --cor: var(--papel-analista); }
li.enfermeira { --cor: var(--papel-enfermeira); }
.marca { flex: none; width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; padding: 0; margin-top: 1px;
  border: 2px dashed var(--eixo); background: var(--superficie); color: #fff; }
button.marca:not(:disabled), a.marca { cursor: pointer; }
button.marca:not(:disabled):hover, a.marca:hover { border-color: var(--destaque); border-style: solid; }
.passos .feito .marca { border: none; background: var(--st-ativo); }
.passos .feito button.marca:not(:disabled):hover { background: var(--st-ocioso); }
.texto { display: block; font-size: 13px; line-height: 1.3; }
.papel { display: block; font-size: 11.5px; font-weight: 700; color: var(--cor); }
.conteudo { min-width: 0; }
.quem { display: block; font-size: 11.5px; color: var(--texto-fraco); }
.linha { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; margin-top: 2px; }
.linha .quem { display: inline; }
.passos .achado .marca { border: 2px solid var(--borda-c5d6f0); background: var(--fundo-e8f0fb); color: var(--texto-1a73c8);
  font-size: 11px; font-weight: 800; }
.passos .alerta .marca { border: 2px solid var(--borda-f0c860); background: var(--fundo-fff4d6); color: var(--texto-8a5c00);
  font-size: 12px; font-weight: 800; }
.h-botao.confirmar { color: var(--texto-1a73c8); border-color: var(--borda-c5d6f0); }
.h-botao.rever { color: var(--texto-8a5c00); border-color: var(--borda-f0c860); }
.docs { list-style: none; margin: 6px 0 2px; padding: 0; display: grid; grid-template-columns: minmax(0, 1fr); gap: 2px; font-size: 12px; color: var(--texto-2); }
.docs li { display: flex; align-items: center; gap: 6px; }
.docs .ponto { background: var(--st-ocioso); }
.docs .ok .ponto { background: var(--st-ativo); }
.riscos { font-size: 12px; color: var(--texto-2); }
.riscos.falta { color: var(--st-ocioso); font-weight: 600; }
.numeros { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; margin: 0; }
.numeros div { border: 1px solid var(--borda); border-radius: 10px; padding: 6px 2px; text-align: center; }
.numeros dd { margin: 0; font-size: 17px; font-weight: 700; color: var(--texto); }
.numeros dt { font-size: 11px; color: var(--texto-2); }
.numeros .atrasadas dd { color: var(--st-ocioso); }
.rodape { display: flex; justify-content: flex-end; }

.contato { display: flex; flex-direction: column; gap: 14px; margin-top: 16px; }
.apoio { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.6fr); gap: 14px; margin-top: 16px; align-items: start; }
@media (max-width: 1080px) { .apoio { grid-template-columns: minmax(0, 1fr); } }
.progresso { height: 8px; border-radius: 99px; background: var(--superficie-2); overflow: hidden; margin: 16px 0 10px; }
.progresso span { display: block; height: 100%; background: var(--marca); transition: width .3s; }
.progresso span.completo { background: var(--st-ativo); }
.resumo { margin: 12px 0 0; font-size: 13px; color: var(--texto-2); }
.ultimos { list-style: none; margin: 10px 0 0; padding: 0; }
.ultimos li { display: grid; grid-template-columns: 82px minmax(0, 1fr); gap: 12px; padding: 10px 0; border-top: 1px solid var(--borda); }
.ultimos li:first-child { border-top: none; }
.ultimos p { margin: 4px 0 0; font-size: 13px; }
.dia { font-size: 12.5px; }
.topo { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px; }
a.h-botao { text-decoration: none; }
</style>
