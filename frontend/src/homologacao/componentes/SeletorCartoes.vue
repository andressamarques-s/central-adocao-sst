<script setup>
// Escolha única em cartões clicáveis (funciona como botões de opção, também pelas setas do teclado)
import { computed, ref, useId } from 'vue'
import Icone from './Icone.vue'

const props = defineProps({
  rotulo: { type: String, required: true },
  opcoes: { type: Array, required: true }, // [{ valor, rotulo, descricao? }]
  modelValue: { type: [String, Number], default: '' },
  erro: { type: String, default: '' },
  compacto: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue'])
const id = useId()
const grupo = ref(null)
// Só um cartão entra na ordem do Tab: o marcado, ou o primeiro
const foco = computed(() => Math.max(0, props.opcoes.findIndex((o) => o.valor === props.modelValue)))

function mover(indice, passo) {
  const destino = (indice + passo + props.opcoes.length) % props.opcoes.length
  emit('update:modelValue', props.opcoes[destino].valor)
  grupo.value.children[destino].focus()
}
</script>

<template>
  <div class="seletor">
    <span :id="id" class="rotulo">{{ rotulo }}</span>
    <div ref="grupo" class="opcoes" :class="{ compacto }" role="radiogroup" :aria-labelledby="id">
      <button v-for="(o, i) in opcoes" :key="o.valor" type="button" role="radio" class="opcao"
              :aria-checked="o.valor === modelValue" :tabindex="i === foco ? 0 : -1" @click="emit('update:modelValue', o.valor)"
              @keydown.right.prevent="mover(i, 1)" @keydown.down.prevent="mover(i, 1)"
              @keydown.left.prevent="mover(i, -1)" @keydown.up.prevent="mover(i, -1)">
        <span class="marca"><Icone v-if="o.valor === modelValue" nome="ok" :tamanho="12" /></span>
        <span><b>{{ o.rotulo }}</b><small v-if="o.descricao">{{ o.descricao }}</small></span>
      </button>
    </div>
    <p v-if="erro" class="h-erro-campo">{{ erro }}</p>
  </div>
</template>

<style scoped>
.seletor { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.rotulo { font-size: 13px; font-weight: 600; color: var(--texto-2); }
.opcoes { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
.opcoes.compacto { display: flex; flex-wrap: wrap; gap: 8px; }
.opcao { display: flex; align-items: flex-start; gap: 10px; text-align: left; border-radius: 10px; padding: 12px 14px; color: var(--texto);
  transition: border-color .15s, background-color .15s; }
.opcao:hover { border-color: var(--destaque); }
.compacto .opcao { padding: 7px 13px; align-items: center; border-radius: 99px; }
.opcao[aria-checked="true"] { border-color: var(--destaque); background: var(--apoio-fundo); box-shadow: 0 0 0 1px var(--destaque); }
.opcao b { display: block; font-weight: 700; }
.opcao small { display: block; color: var(--texto-fraco); font-size: 12px; margin-top: 2px; }
.marca { flex: none; width: 16px; height: 16px; margin-top: 2px; border-radius: 50%; border: 1.5px solid var(--eixo); display: grid; place-items: center; }
.compacto .marca { margin-top: 0; }
[aria-checked="true"] .marca { background: var(--marca); border-color: var(--marca); color: #fff; }
</style>
