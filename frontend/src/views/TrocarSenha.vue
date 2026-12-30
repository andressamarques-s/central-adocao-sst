<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, NaoAutenticado } from '../api.js'
import { encerrarSessao, sessao } from '../sessao.js'

// Primeiro acesso (ou senha redefinida pela Administração): a pessoa cria a própria senha antes de usar o sistema
const router = useRouter()
const nova = ref('')
const confirmacao = ref('')
const erro = ref('')
const enviando = ref(false)

async function salvar() {
  erro.value = ''
  if (nova.value !== confirmacao.value) { erro.value = 'As duas senhas não são iguais'; return }
  enviando.value = true
  try {
    Object.assign(sessao, await api.trocarSenha(nova.value, confirmacao.value))
    router.replace('/')
  } catch (e) {
    if (e instanceof NaoAutenticado) window.location.assign('/entrar')  // a sessão venceu: entrar de novo
    else erro.value = e.message || 'Não foi possível trocar a senha'
  } finally {
    enviando.value = false
  }
}

async function sair() {
  try {
    await encerrarSessao()
    router.push('/entrar')
  } catch {
    window.location.assign('/entrar')
  }
}
</script>

<template>
  <main class="centro">
    <form class="cartao caixa" @submit.prevent="salvar">
      <img class="logo" src="/imagens/marca-demo.png" alt="Clínica Exemplo" />
      <h1>Crie sua nova senha</h1>
      <p class="subtitulo">{{ sessao.usuario }}, sua senha atual é temporária. Para continuar, crie uma senha que só você saiba.</p>
      <label>Nova senha <input v-model="nova" type="password" autocomplete="new-password" required autofocus aria-describedby="regras-da-senha" /></label>
      <label>Repita a nova senha <input v-model="confirmacao" type="password" autocomplete="new-password" required /></label>
      <ul id="regras-da-senha" class="regras">
        <li>pelo menos 8 caracteres, e não só números;</li>
        <li>não use senhas comuns nem parecidas com seu nome ou usuário;</li>
        <li>diferente da senha temporária.</li>
      </ul>
      <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
      <button class="primario" type="submit" :disabled="enviando">{{ enviando ? 'Salvando…' : 'Salvar nova senha' }}</button>
      <button type="button" class="fantasma" :disabled="enviando" @click="sair">Sair</button>
    </form>
  </main>
</template>

<style scoped>
.centro { min-height: 100vh; display: grid; place-items: center; padding: 16px; }
.caixa { width: 100%; max-width: 380px; display: flex; flex-direction: column; gap: 12px; padding: 28px 24px; border-top: 4px solid var(--destaque); }
.logo { width: 100%; max-width: 300px; height: auto; align-self: center; margin-bottom: 4px; }
h1, .subtitulo { text-align: center; }
label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--texto-2); }
.regras { margin: 0; padding-left: 18px; font-size: 12px; color: var(--texto-2); }
.erro { margin: 0; }
</style>
