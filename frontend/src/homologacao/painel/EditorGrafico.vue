<script setup>
// Gaveta do botão Editar: muda o desenho de um gráfico. Vale na hora na tela de quem mexe; para todos, só com Salvar.
import { computed, onMounted, onUnmounted } from 'vue'
import { GRUPOS, MESES, METRICAS } from './calculo.js'
import { LARGURAS, PALETAS, TIPOS } from './config.js'

const props = defineProps({
  config: { type: Object, required: true },
  unioes: { type: Array, required: true },
  podeSalvar: Boolean,
  ajustado: Boolean, // há mudança que ainda não foi salva
  salvo: Boolean, // alguém já salvou este gráfico para todos
  ocupado: Boolean,
  erro: { type: String, default: '' },
})
const emit = defineEmits(['mudar', 'fechar', 'salvar', 'desfazer', 'original'])

const umIndicador = computed(() => ['mapa', 'medidor'].includes(props.config.tipo) || props.config.dividir === 'treino')
const agrupa = computed(() => !['mapa', 'medidor'].includes(props.config.tipo))
const empilha = computed(() => ['colunas', 'barras'].includes(props.config.tipo))

const mudar = (mudancas) => emit('mudar', mudancas)
const trocarTipo = (tipo) => mudar(tipo === 'mapa' ? { tipo, grupo: 'estado' } : { tipo })
const trocarDe = (de) => mudar({ de, ate: Math.max(de, props.config.ate) })
const trocarAte = (ate) => mudar({ ate, de: Math.min(ate, props.config.de) })
function marcar(metrica, marcada) {
  if (umIndicador.value) return mudar({ metricas: [metrica] })
  const metricas = marcada ? [...props.config.metricas, metrica] : props.config.metricas.filter((m) => m !== metrica)
  if (metricas.length) mudar({ metricas })
}
const esc = (e) => { if (e.key === 'Escape') emit('fechar') }
onMounted(() => window.addEventListener('keydown', esc))
onUnmounted(() => window.removeEventListener('keydown', esc))
</script>

<template>
  <div class="fundo" @click="emit('fechar')"></div>
  <aside class="gaveta" role="dialog" aria-label="Editar gráfico">
    <h3>Editar gráfico</h3>
    <label>Título
      <input type="text" maxlength="80" :value="config.titulo" @change="mudar({ titulo: $event.target.value })">
    </label>
    <label>Tipo de gráfico
      <select :value="config.tipo" @change="trocarTipo($event.target.value)">
        <option v-for="(nome, v) in TIPOS" :key="v" :value="v">{{ nome }}</option>
      </select>
    </label>
    <label v-if="agrupa">Agrupar por
      <select :value="config.grupo" @change="mudar({ grupo: $event.target.value })">
        <option v-for="(g, v) in GRUPOS" :key="v" :value="v">{{ g.nome }}</option>
      </select>
    </label>
    <label v-if="agrupa && config.grupo !== 'treino'" class="caixa">
      <input type="checkbox" :checked="config.dividir === 'treino'" @change="mudar({ dividir: $event.target.checked ? 'treino' : '' })">
      Separar por treinamento
    </label>
    <fieldset>
      <legend>Indicadores</legend>
      <label v-for="(m, v) in METRICAS" :key="v" class="caixa">
        <input :type="umIndicador ? 'radio' : 'checkbox'" :checked="umIndicador ? config.metricas[0] === v : config.metricas.includes(v)"
               @change="marcar(v, $event.target.checked)">
        {{ m.nome }}
      </label>
    </fieldset>
    <div class="par">
      <label>Período de
        <select :value="config.de" @change="trocarDe(Number($event.target.value))">
          <option v-for="(m, i) in MESES" :key="i" :value="i">{{ m }}</option>
        </select>
      </label>
      <label>até
        <select :value="config.ate" @change="trocarAte(Number($event.target.value))">
          <option v-for="(m, i) in MESES" :key="i" :value="i">{{ m }}</option>
        </select>
      </label>
    </div>
    <label>Só a união
      <select :value="config.uniao" @change="mudar({ uniao: $event.target.value })">
        <option value="">Todas</option>
        <option v-for="u in unioes" :key="u" :value="u">{{ u }}</option>
      </select>
    </label>
    <label>Cores
      <select :value="config.paleta" @change="mudar({ paleta: $event.target.value })">
        <option v-for="(p, v) in PALETAS" :key="v" :value="v">{{ p.nome }}</option>
      </select>
    </label>
    <label>Largura
      <select :value="config.col" @change="mudar({ col: Number($event.target.value) })">
        <option v-for="(nome, v) in LARGURAS" :key="v" :value="Number(v)">{{ nome }}</option>
      </select>
    </label>
    <label v-if="empilha" class="caixa">
      <input type="checkbox" :checked="config.empilhar" @change="mudar({ empilhar: $event.target.checked })"> Empilhar
    </label>
    <label class="caixa">
      <input type="checkbox" :checked="config.rotulos" @change="mudar({ rotulos: $event.target.checked })"> Mostrar números
    </label>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <div class="botoes">
      <button v-if="podeSalvar" type="button" class="h-botao principal" :disabled="!ajustado || ocupado" @click="emit('salvar')">Salvar para todos</button>
      <button type="button" class="h-botao" @click="emit('fechar')">Concluir</button>
      <button v-if="ajustado" type="button" class="h-botao" @click="emit('desfazer')">Desfazer meus ajustes</button>
      <button v-if="podeSalvar && salvo" type="button" class="h-botao" :disabled="ocupado" @click="emit('original')">Voltar ao original para todos</button>
    </div>
  </aside>
</template>

<style scoped>
.fundo { position: fixed; inset: 0; background: rgb(11 35 64 / 14%); z-index: 60; }
.gaveta { position: fixed; top: 0; right: 0; bottom: 0; width: min(320px, 92vw); overflow: auto; z-index: 61; background: var(--superficie); color: var(--texto); border-left: 1px solid var(--borda); box-shadow: -8px 0 24px rgb(11 35 64 / 20%); padding: 18px; display: flex; flex-direction: column; gap: 12px; }
h3 { margin: 0; color: var(--destaque); }
label, legend { display: flex; flex-direction: column; gap: 3px; font-size: 12px; font-weight: 700; color: var(--texto-2); }
select, input[type='text'] { width: 100%; min-width: 0; }
fieldset { border: 0; margin: 0; padding: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
legend { margin-bottom: 4px; padding: 0; }
.caixa input { width: auto; flex: none; margin: 0; }
.caixa { flex-direction: row; align-items: center; gap: 6px; font-weight: 400; font-size: 13px; color: var(--texto); }
.par { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.botoes { display: flex; flex-direction: column; gap: 6px; }
.botoes button { justify-content: center; }
.principal:not(:disabled) { background: var(--marca); border-color: var(--marca); color: #fff; }
.erro { margin: 0; font-size: 13px; color: #c2362b; }
</style>
