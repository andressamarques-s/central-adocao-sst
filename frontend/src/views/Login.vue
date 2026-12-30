<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import { carregarSessao } from '../sessao.js'

const route = useRoute()
const router = useRouter()
const usuario = ref('')
const senha = ref('')
const erro = ref('')
const enviando = ref(false)

async function entrar() {
  erro.value = ''
  enviando.value = true
  try {
    await carregarSessao() // garante o cookie CSRF antes do POST
    await api.entrar(usuario.value, senha.value)
    await carregarSessao()
    router.replace(route.query.voltar || '/')
  } catch (e) {
    erro.value = e.message || 'Não foi possível entrar'
  } finally {
    enviando.value = false
  }
}
</script>

<template>
  <main class="centro">
    <form class="cartao caixa" @submit.prevent="entrar">
      <img class="logo" src="/imagens/marca-demo.png" alt="Clínica Exemplo" />
      <h1>Central de Homologações</h1>
      <p class="subtitulo">Adoção dos módulos do SOC e saúde ocupacional.</p>
      <label>Usuário <input v-model="usuario" autocomplete="username" required autofocus /></label>
      <label>Senha <input v-model="senha" type="password" autocomplete="current-password" required /></label>
      <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
      <button class="primario" type="submit" :disabled="enviando">{{ enviando ? 'Entrando…' : 'Entrar' }}</button>
    </form>
  </main>
</template>

<style scoped>
.centro { min-height: 100vh; display: grid; place-items: center; padding: 16px; }
.caixa { width: 100%; max-width: 380px; display: flex; flex-direction: column; gap: 12px; padding: 28px 24px; border-top: 4px solid var(--destaque); }
.logo { width: 100%; max-width: 300px; height: auto; align-self: center; margin-bottom: 4px; }
h1, .subtitulo { text-align: center; }
h1 { color: var(--texto-2); font-weight: 600; }
label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--texto-2); }
.erro { margin: 0; }
</style>
