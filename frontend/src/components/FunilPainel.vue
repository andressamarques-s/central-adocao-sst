<script setup>
// Funil no título de uma coluna que abre uma caixinha com o que a tela colocar dentro (selects, datas…). Serve às telas
// em que quem filtra é o servidor (lista paginada), onde o FiltroTabela não consegue agir. Uso, dentro do <th>:
//   <th :class="{ 'fx-ativo': filtro.funcao }">Contato <FunilPainel rotulo="Contato" :ativo="!!filtro.funcao" @limpar="…"> <label>…</label> </FunilPainel></th>
import { onBeforeUnmount, onMounted, ref } from 'vue'

defineProps({ rotulo: { type: String, required: true }, ativo: Boolean })
defineEmits(['limpar'])

const aberto = ref(false)
const x = ref(0)
const y = ref(0)
const botao = ref(null)
const caixa = ref(null)
let largura = 0

function alternar() {
  if (aberto.value) { aberto.value = false; return }
  const r = botao.value.getBoundingClientRect()
  largura = window.innerWidth
  x.value = Math.max(8, Math.min(r.left, window.innerWidth - 300))
  y.value = r.bottom + 4
  aberto.value = true
}
const aoClicarFora = (e) => { if (aberto.value && !caixa.value?.contains(e.target) && !botao.value?.contains(e.target)) aberto.value = false }
const aoRolar = (e) => { if (aberto.value && !caixa.value?.contains(e.target)) aberto.value = false }
const aoRedimensionar = () => { if (aberto.value && window.innerWidth !== largura) aberto.value = false }  // só a largura: o teclado do celular muda a altura

onMounted(() => {
  document.addEventListener('pointerdown', aoClicarFora)
  window.addEventListener('scroll', aoRolar, true)
  window.addEventListener('resize', aoRedimensionar)
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', aoClicarFora)
  window.removeEventListener('scroll', aoRolar, true)
  window.removeEventListener('resize', aoRedimensionar)
})
</script>

<template>
  <button ref="botao" type="button" class="fx-btn" :aria-label="`Filtrar ${rotulo}`" :title="`Filtrar ${rotulo}`" aria-haspopup="dialog"
          :aria-expanded="aberto" @click.stop="alternar">
    <svg viewBox="0 0 20 20" width="12" height="12" aria-hidden="true"><path d="M3 4h14l-5.5 6.5V16l-3-1.5v-4z" fill="currentColor" /></svg>
  </button>
  <Teleport to="body">
    <div v-if="aberto" ref="caixa" class="caixa-livre" role="dialog" :aria-label="`Filtro: ${rotulo}`" :style="{ top: `${y}px`, left: `${x}px` }"
         @keydown.esc.stop="aberto = false">
      <slot />
      <div class="rodape">
        <button type="button" @click="$emit('limpar')">Limpar</button>
        <button type="button" class="ok" @click="aberto = false">Fechar</button>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.caixa-livre { position: fixed; z-index: 1000; display: flex; flex-direction: column; gap: 10px; width: 280px; max-width: calc(100vw - 16px); box-sizing: border-box; padding: 12px;
  background: var(--superficie); color: var(--texto); border: 1px solid var(--eixo); border-radius: 10px; box-shadow: 0 8px 24px rgba(11, 30, 50, .22);
  font-size: 13px; font-weight: 400; text-align: left; white-space: normal; text-transform: none; }
.caixa-livre :slotted(label) { display: flex; flex-direction: column; gap: 3px; font-size: 12px; font-weight: 600; color: var(--texto-2); }
.caixa-livre :slotted(.autocompletar) { min-width: 0; max-width: none; }
.caixa-livre :slotted(label.marcar) { flex-direction: row; align-items: center; gap: 6px; }
.caixa-livre :slotted(select), .caixa-livre :slotted(input:not([type='checkbox'])) { width: 100%; box-sizing: border-box; font-weight: 400; }
.rodape { display: flex; justify-content: flex-end; gap: 8px; }
.rodape button { padding: 6px 12px; font-weight: 600; }
.rodape .ok { background: var(--marca); color: var(--destaque-texto); border-color: var(--destaque); }
</style>
