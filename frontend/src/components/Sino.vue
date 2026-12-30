<script setup>
// Sino da barra do topo: recados da equipe e avisos automáticos. Quem foi liberado escreve e retira recados.
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api.js'
import { avisos, esquecerAvisos, INTERVALO, lerAvisos, quando } from '../avisos.js'

const aberto = ref(false)
const novos = ref([]) // o que estava sem ler quando a lista foi aberta: continua destacado até fechar
const escrevendo = ref(false)
const vazio = () => ({ titulo: '', texto: '', publico: 'equipe', manutencao: false, inicio: '', fim: '' })
const form = reactive(vazio())
const erro = ref('')
const enviando = ref(false)
const botao = ref(null)
const painel = ref(null)

const rotulo = computed(() => (avisos.naoLidos ? `Avisos, ${avisos.naoLidos} sem ler` : 'Avisos'))

async function marcarLidos() {
  const chaves = avisos.itens.filter((i) => !i.lido).map((i) => i.chave)
  if (!chaves.length) return
  novos.value = [...novos.value, ...chaves]
  avisos.itens.forEach((i) => { i.lido = true })
  avisos.naoLidos = 0
  try { await api.marcarAvisosLidos(chaves) } catch { /* volta como não lido na próxima leitura */ }
}
async function abrir() {
  aberto.value = true
  novos.value = []
  await nextTick()
  painel.value?.focus()
  await lerAvisos()
  if (aberto.value) await marcarLidos()
}
function fechar() {
  aberto.value = false
  escrevendo.value = false
  erro.value = ''
  botao.value?.focus()
}

async function enviar() {
  erro.value = ''
  if (form.publico === 'todos' && !window.confirm('Enviar para todos os usuários, inclusive clientes?')) return
  enviando.value = true
  try {
    await api.enviarAviso({ ...form })
    Object.assign(form, vazio())
    escrevendo.value = false
    await lerAvisos()
  } catch (e) {
    erro.value = e.message
  } finally {
    enviando.value = false
  }
}
async function retirar(item) {
  if (!window.confirm(`Retirar o aviso "${item.titulo}"? Ele some para todo mundo.`)) return
  erro.value = ''
  try {
    await api.retirarAviso(item.id)
  } catch (e) {
    erro.value = e.message
  }
  await lerAvisos()
}

// Relê ao trocar de tela (no máximo a cada 5 minutos) e de tempos em tempos com a tela parada
const route = useRoute()
watch(() => route.path, () => { if (Date.now() - avisos.lidoEm > INTERVALO) lerAvisos() })
let relogio
onMounted(() => { esquecerAvisos(); lerAvisos(); relogio = setInterval(lerAvisos, INTERVALO) })
onBeforeUnmount(() => clearInterval(relogio))
</script>

<template>
  <button ref="botao" type="button" class="sino" :aria-label="rotulo" :title="rotulo" :aria-expanded="aberto" @click="aberto ? fechar() : abrir()">
    <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M6 9a6 6 0 0 1 12 0c0 5 2 6 2 7H4c0-1 2-2 2-7M10 20a2 2 0 0 0 4 0" />
    </svg>
    <span v-if="avisos.naoLidos" class="contagem" aria-hidden="true">{{ avisos.naoLidos > 9 ? '9+' : avisos.naoLidos }}</span>
  </button>

  <Teleport to="body">
    <template v-if="aberto">
      <div class="sino-fundo" @click="fechar"></div>
      <aside ref="painel" class="sino-painel" role="dialog" aria-label="Avisos" tabindex="-1" @keydown.esc="fechar">
        <div class="cabeca">
          <h2>Avisos</h2>
          <button type="button" class="fechar" aria-label="Fechar avisos" @click="fechar">×</button>
        </div>

        <button v-if="avisos.podeEnviar && !escrevendo" type="button" class="primario" @click="escrevendo = true">Novo aviso</button>
        <form v-if="escrevendo" class="novo" novalidate @submit.prevent="enviar">
          <label>Título<input v-model="form.titulo" type="text" maxlength="100" /></label>
          <label>Mensagem<textarea v-model="form.texto" rows="3" maxlength="1000" placeholder="Não inclua dados de pessoas"></textarea></label>
          <label>Para quem
            <select v-model="form.publico">
              <option value="equipe">Equipe</option>
              <option value="todos">Todos os usuários</option>
            </select>
          </label>
          <label class="caixa"><input v-model="form.manutencao" type="checkbox" />É uma manutenção</label>
          <template v-if="form.manutencao">
            <label>Começa em<input v-model="form.inicio" type="datetime-local" /></label>
            <label>Termina em<input v-model="form.fim" type="datetime-local" /></label>
          </template>
          <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
          <div class="botoes">
            <button type="submit" class="primario" :disabled="enviando">{{ enviando ? 'Enviando…' : 'Enviar' }}</button>
            <button type="button" @click="escrevendo = false; erro = ''">Cancelar</button>
          </div>
        </form>

        <p v-if="erro && !escrevendo" class="erro" role="alert">{{ erro }}</p>
        <p v-if="!avisos.itens.length" class="fraco">Nenhum aviso.</p>
        <ul v-else>
          <li v-for="i in avisos.itens" :key="i.chave" :class="{ novo_item: novos.includes(i.chave), automatico: i.automatico }">
            <b>{{ i.titulo }}</b>
            <span v-if="i.manutencao">De {{ quando(i.inicio) }} até {{ quando(i.fim) }}.</span>
            <span v-if="i.texto" class="texto">{{ i.texto }}</span>
            <small v-if="!i.automatico" class="fraco">
              {{ quando(i.enviado_em) }}<template v-if="i.enviado_por"> · {{ i.enviado_por }}</template><template v-if="avisos.podeEnviar"> · {{ i.publico === 'todos' ? 'Todos' : 'Equipe' }}</template>
            </small>
            <button v-if="avisos.podeEnviar && !i.automatico" type="button" class="retirar" @click="retirar(i)">Retirar</button>
          </li>
        </ul>
      </aside>
    </template>
  </Teleport>
</template>

<style scoped>
.sino { all: unset; position: relative; cursor: pointer; flex-shrink: 0; display: grid; place-items: center; width: 36px; height: 36px; border-radius: 8px; color: var(--texto-2); }
.sino:hover { background: var(--superficie-2); }
.sino:focus-visible { outline: 2px solid var(--destaque); }
.contagem { position: absolute; top: -2px; right: -4px; min-width: 16px; padding: 0 4px; border-radius: 99px; background: var(--erro); color: #fff;
  font-size: 10px; font-weight: 700; line-height: 16px; text-align: center; }
.sino-fundo { position: fixed; inset: 0; background: rgb(11 35 64 / 14%); z-index: 70; }
.sino-painel { position: fixed; top: 0; right: 0; bottom: 0; width: min(360px, 94vw); overflow: auto; z-index: 71; background: var(--superficie); color: var(--texto);
  border-left: 1px solid var(--borda); box-shadow: -8px 0 24px rgb(11 35 64 / 20%); padding: 18px; display: flex; flex-direction: column; gap: 12px; }
.cabeca { display: flex; align-items: center; justify-content: space-between; }
.fechar { border: 0; background: none; font-size: 22px; line-height: 1; padding: 2px 8px; }
.novo { display: flex; flex-direction: column; gap: 10px; padding-bottom: 12px; border-bottom: 1px solid var(--borda); }
.novo label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; font-weight: 600; }
.novo textarea { font: inherit; color: inherit; background: var(--superficie); border: 1px solid var(--eixo); border-radius: 8px; padding: 7px 10px; resize: vertical; }
.novo .caixa { flex-direction: row; align-items: center; gap: 8px; font-weight: 400; }
.novo .caixa input { width: 16px; height: 16px; min-height: 0; flex: none; margin: 0; }
.botoes { display: flex; gap: 8px; }
ul { list-style: none; margin: 0; padding: 0; }
li { display: flex; flex-direction: column; gap: 3px; padding: 11px 10px; border-top: 1px solid var(--borda); font-size: 13px; border-left: 3px solid transparent; }
li.automatico { border-left-color: var(--st-atencao); }
li.novo_item { background: var(--apoio-fundo); }
.texto { white-space: pre-line; overflow-wrap: anywhere; }
.retirar { align-self: flex-start; background: none; border: 0; padding: 2px 0; color: var(--destaque); font-weight: 700; font-size: 12px; }
.erro { margin: 0; font-size: 13px; color: var(--erro); }
</style>
