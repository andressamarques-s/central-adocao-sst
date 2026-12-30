<script setup>
// Caixa do filtro de uma coluna, estilo planilha: ordenar, faixa (datas e números), busca e lista com caixas de marcar.
// Quem abre e guarda o resultado é o FiltroTabela; aqui só se monta o pedido (formatos em filtroTabela.js).
//   coluna: a coluna do filtro   opcoes: valores diferentes que ela tem agora   pedido: o filtro atual (ou undefined)
//   dirOrdem: 1, -1 ou 0 (a tabela está ordenada por esta coluna?)   x, y: posição na tela
// Coluna com `unico: true` aceita um valor só e `lista: true` nunca vira texto digitado (telas cuja exportação leva o filtro
// e só entende isso).
import { computed, nextTick, onMounted, ref } from 'vue'
import { normalizar } from '../filtroTabela.js'

const props = defineProps({
  coluna: { type: Object, required: true },
  opcoes: { type: Array, default: () => [] },
  pedido: { type: [String, Object], default: undefined },
  dirOrdem: { type: Number, default: 0 },
  x: { type: Number, default: 0 },
  y: { type: Number, default: 0 },
})
const emit = defineEmits(['aplicar', 'limpar', 'ordenar', 'fechar'])

const MAXIMO = 300  // itens desenhados na lista; a busca estreita o resto
const ehData = props.coluna.tipo === 'data'
const ehNum = props.coluna.tipo === 'num'
const unico = !!props.coluna.unico
const soEscolher = !!props.coluna.lista  // coluna que nunca é digitada: a busca só estreita a lista
const rotulosOrdem = ehData ? ['Do mais antigo ao mais recente', 'Do mais recente ao mais antigo']
  : ehNum ? ['Do menor para o maior', 'Do maior para o menor'] : ['De A a Z', 'De Z a A']

const caixa = ref(null)
const campoBusca = ref(null)
const busca = ref('')
const tocou = ref(false)  // marcou ou desmarcou algum item à mão
const de = ref(props.pedido?.de || '')
const ate = ref(props.pedido?.ate || '')

// O que vem marcado ao abrir: sem filtro, tudo; filtro digitado, o que contém o texto
function marcadosAoAbrir() {
  const p = props.pedido
  if (typeof p === 'string') return new Set(props.opcoes.filter((o) => normalizar(o).includes(normalizar(p))))
  if (p?.igual) return new Set([p.igual])
  if (p?.lista) return new Set(p.lista)
  return unico ? new Set() : new Set(props.opcoes)
}
const marcados = ref(marcadosAoAbrir())
const textoAoAbrir = typeof props.pedido === 'string' ? props.pedido : ''
if (textoAoAbrir) busca.value = textoAoAbrir

const achadas = computed(() => {
  const termo = normalizar(busca.value)
  return termo ? props.opcoes.filter((o) => normalizar(o).includes(termo)) : props.opcoes
})
const visiveis = computed(() => achadas.value.slice(0, MAXIMO))
const todasMarcadas = computed(() => achadas.value.length > 0 && achadas.value.every((o) => marcados.value.has(o)))
const rotuloDe = (o) => (ehNum ? Number(o).toLocaleString('pt-BR') : o)

// Digitou na busca: as que aparecem ficam marcadas (como na planilha)
function aoBuscar() {
  if (unico || soEscolher) { tocou.value = false; return }  // a busca só estreita a lista
  tocou.value = false
  marcados.value = busca.value.trim() ? new Set(achadas.value) : new Set(props.opcoes)
}
function alternar(valor) {
  tocou.value = true
  if (unico) { marcados.value = new Set([valor]); return }
  const novo = new Set(marcados.value)
  novo.has(valor) ? novo.delete(valor) : novo.add(valor)
  marcados.value = novo
}
function alternarTudo() {
  tocou.value = true
  const novo = new Set(marcados.value)
  for (const o of achadas.value) todasMarcadas.value ? novo.delete(o) : novo.add(o)
  marcados.value = novo
}

const temLista = !ehData && props.opcoes.length > 0
const podeAplicar = computed(() => !temLista || marcados.value.size > 0)

function aplicar() {
  const pedido = {}
  if (de.value) pedido.de = de.value
  if (ate.value) pedido.ate = ate.value
  if (temLista) {
    const escolhidos = [...marcados.value]
    const textoDigitado = busca.value.trim()
    if (typeof props.pedido === 'string' && !tocou.value && textoDigitado === textoAoAbrir) return emit('fechar')  // nada mudou
    if (textoDigitado && !tocou.value && !ehNum && !soEscolher) return emit('aplicar', textoDigitado)  // "contém", como digitado antes
    if (escolhidos.length === 1) pedido.igual = escolhidos[0]
    else if (escolhidos.length < props.opcoes.length) pedido.lista = escolhidos
  }
  if (!Object.keys(pedido).length) return emit('limpar')
  emit('aplicar', pedido)
}

// Enter num campo de digitação aplica (nos botões, o Enter continua sendo o clique deles)
function aoEnter(e) {
  if (e.target.tagName === 'INPUT' && e.target.type !== 'checkbox' && e.target.type !== 'radio' && podeAplicar.value) {
    e.preventDefault()
    aplicar()
  }
}

onMounted(async () => {
  await nextTick()
  const r = caixa.value?.getBoundingClientRect()
  if (r && r.bottom > window.innerHeight - 8) caixa.value.style.top = `${Math.max(8, window.innerHeight - r.height - 8)}px`
  ;(campoBusca.value || caixa.value?.querySelector('input'))?.focus()
})
</script>

<template>
  <div ref="caixa" class="caixa" role="dialog" :aria-label="`Filtro: ${coluna.rotulo}`" :style="{ top: `${y}px`, left: `${x}px` }"
       @keydown.esc.stop="emit('fechar')" @keydown.enter="aoEnter">
    <div class="ordem">
      <button type="button" :class="{ vale: dirOrdem === 1 }" @click="emit('ordenar', 1)">{{ rotulosOrdem[0] }}</button>
      <button type="button" :class="{ vale: dirOrdem === -1 }" @click="emit('ordenar', -1)">{{ rotulosOrdem[1] }}</button>
    </div>

    <div v-if="ehData || ehNum" class="faixa">
      <input v-model="de" :type="ehData ? 'date' : 'number'" :placeholder="ehNum ? 'de' : undefined" :aria-label="`${coluna.rotulo}: de`" />
      <span>até</span>
      <input v-model="ate" :type="ehData ? 'date' : 'number'" :placeholder="ehNum ? 'até' : undefined" :aria-label="`${coluna.rotulo}: até`" />
    </div>

    <template v-if="temLista">
      <input ref="campoBusca" v-model="busca" type="search" class="busca" :placeholder="`Buscar em ${coluna.rotulo}`"
             :aria-label="`Buscar em ${coluna.rotulo}`" @input="aoBuscar" />
      <div class="lista">
        <label v-if="!unico"><input type="checkbox" :checked="todasMarcadas" @change="alternarTudo" /> <b>(Selecionar tudo)</b></label>
        <label v-for="o in visiveis" :key="o">
          <input :type="unico ? 'radio' : 'checkbox'" :checked="marcados.has(o)" @change="alternar(o)" /> {{ rotuloDe(o) }}
        </label>
        <p v-if="achadas.length > MAXIMO" class="mais">Mostrando {{ MAXIMO }} de {{ achadas.length.toLocaleString('pt-BR') }}. Digite para achar os outros.</p>
        <p v-if="!achadas.length" class="mais">Nada encontrado.</p>
      </div>
    </template>

    <div class="rodape">
      <button type="button" @click="emit('limpar')">Limpar</button>
      <button type="button" class="ok" :disabled="!podeAplicar" @click="aplicar">OK</button>
    </div>
  </div>
</template>

<style scoped>
.caixa { position: fixed; z-index: 1000; width: 272px; max-width: calc(100vw - 16px); box-sizing: border-box; padding: 10px;
  background: var(--superficie); color: var(--texto); border: 1px solid var(--eixo); border-radius: 10px; box-shadow: 0 8px 24px rgba(11, 30, 50, .22);
  font-size: 13px; font-weight: 400; text-align: left; white-space: normal; }
.ordem { display: flex; flex-direction: column; padding-bottom: 6px; margin-bottom: 8px; border-bottom: 1px solid var(--grade); }
.ordem button { background: none; border: 0; text-align: left; padding: 5px 6px; border-radius: 6px; color: var(--texto); font-size: 13px; }
.ordem button:hover { background: var(--superficie-2); }
.ordem button.vale { color: var(--destaque); font-weight: 700; }
.faixa { display: flex; align-items: center; gap: 6px; margin-bottom: 8px; color: var(--texto-2); font-size: 12px; }
.faixa input { flex: 1; min-width: 0; padding: 5px 7px; font-size: 13px; }
.busca { width: 100%; box-sizing: border-box; padding: 6px 8px; font-size: 13px; }
.lista { max-height: min(220px, 36vh); overflow: auto; margin: 8px 0; padding: 4px; border: 1px solid var(--grade); border-radius: 6px; }
.lista label { display: flex; align-items: center; gap: 8px; padding: 3px 6px; font-size: 13px; cursor: pointer; }
.lista input { width: auto; margin: 0; }
.mais { margin: 4px 6px; font-size: 12px; color: var(--texto-2); }
.rodape { display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px; }
.rodape button { padding: 6px 12px; font-weight: 600; }
.rodape .ok { background: var(--marca); color: var(--destaque-texto); border-color: var(--destaque); }
.rodape .ok:disabled { opacity: .5; cursor: not-allowed; }
</style>
