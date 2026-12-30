<script setup>
// Menu da pessoa (canto de cima): foto, tema, Administração e sair
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api.js'
import { encerrarSessao, sessao } from '../sessao.js'
import { ROTULO_TEMA, tema, trocarTema } from '../tema.js'

const router = useRouter()
const caixa = ref(null)
const botao = ref(null)
const escolha = ref(null)
const aberto = ref(false)
const erro = ref('')
const enviando = ref(false)

const iniciais = computed(() => {
  const partes = sessao.usuario.split(/[\s._-]+/).filter(Boolean)
  return ((partes[0]?.[0] || '') + (partes.length > 1 ? partes[partes.length - 1][0] : '')).toUpperCase()
})
const endereco = computed(() => (sessao.foto ? `/api/foto/?v=${sessao.foto}` : ''))

async function enviar(evento) {
  const arquivo = evento.target.files[0]
  evento.target.value = ''
  if (!arquivo) return
  erro.value = ''
  enviando.value = true
  try {
    sessao.foto = (await api.enviarFoto(arquivo)).foto
  } catch (e) {
    erro.value = e.message
  } finally {
    enviando.value = false
  }
}
async function remover() {
  if (!window.confirm('Remover a sua foto?')) return
  erro.value = ''
  try {
    await api.removerFoto()
    sessao.foto = null
  } catch (e) {
    erro.value = e.message
  }
}
async function sair() {
  await encerrarSessao()
  router.push('/entrar')
}

const fora = (e) => { if (aberto.value && !caixa.value.contains(e.target)) aberto.value = false }
const esc = () => { aberto.value = false; botao.value.focus() }
onMounted(() => window.addEventListener('click', fora))
onBeforeUnmount(() => window.removeEventListener('click', fora))
</script>

<template>
  <div ref="caixa" class="usuario" @keydown.esc="esc">
    <button ref="botao" type="button" class="abrir" :aria-label="'Menu de ' + sessao.usuario" :aria-expanded="aberto" @click="aberto = !aberto; erro = ''">
      <img v-if="endereco" :src="endereco" alt="" width="36" height="36" />
      <span v-else class="iniciais" aria-hidden="true">{{ iniciais }}</span>
      <svg viewBox="0 0 20 20" width="14" height="14" aria-hidden="true"><path d="M5 8l5 5 5-5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none" /></svg>
    </button>
    <div v-if="aberto" class="menu">
      <div class="quem"><b>{{ sessao.usuario }}</b><small v-if="sessao.equipe">Equipe</small></div>
      <button type="button" :disabled="enviando" @click="escolha.click()">{{ enviando ? 'Enviando…' : sessao.foto ? 'Trocar minha foto' : 'Enviar minha foto' }}</button>
      <input ref="escolha" type="file" accept="image/jpeg,image/png,image/webp" hidden @change="enviar" />
      <button v-if="sessao.foto" type="button" @click="remover">Remover foto</button>
      <p v-if="erro" role="alert">{{ erro }}</p>
      <button type="button" title="Trocar o tema: automático, claro ou escuro" @click="trocarTema">Tema: {{ ROTULO_TEMA[tema.escolha] }}</button>
      <a v-if="sessao.equipe" href="/admin/">Administração</a>
      <button type="button" @click="sair">Sair</button>
    </div>
  </div>
</template>

<style scoped>
.usuario { position: relative; flex-shrink: 0; }
.abrir { display: flex; align-items: center; gap: 6px; border: 0; background: none; padding: 0; border-radius: 99px; color: var(--texto-2); }
.abrir img, .iniciais { width: 36px; height: 36px; border-radius: 50%; object-fit: cover; }
.iniciais { display: grid; place-items: center; background: var(--apoio-fundo); color: var(--destaque); font-weight: 700; font-size: 13px; }
.menu { position: absolute; top: calc(100% + 8px); right: 0; width: 230px; z-index: 50; display: flex; flex-direction: column;
  background: var(--superficie); border: 1px solid var(--borda); border-radius: 12px; box-shadow: 0 12px 30px rgb(0 0 0 / 16%); padding: 6px; font-size: 13px; }
.quem { display: flex; flex-direction: column; padding: 8px 10px; margin-bottom: 4px; border-bottom: 1px solid var(--borda); overflow-wrap: anywhere; }
.quem small { color: var(--texto-fraco); }
.menu button, .menu a { text-align: left; border: 0; border-radius: 8px; background: none; padding: 8px 10px; color: var(--texto); }
.menu button:hover, .menu a:hover { background: var(--superficie-2); text-decoration: none; }
.menu p { margin: 0; padding: 4px 10px; color: var(--erro); }
</style>
