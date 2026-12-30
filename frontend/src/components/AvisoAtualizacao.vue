<script setup>
// Faixa no topo para a equipe quando há atualização atrasada ou o robô parou no captcha e, para superusuários,
// cópia de segurança atrasada (backend: core/atualizacao.py)
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api.js'

const INTERVALO = 5 * 60 * 1000
const avisos = ref([])
const copia = ref(null)
const captcha = ref(null)
let lidoEm = 0

async function ler() {
  lidoEm = Date.now()
  try {
    const resposta = await api.atualizacao()
    avisos.value = resposta.avisos
    copia.value = resposta.copia
    captcha.value = resposta.captcha
  } catch {
    /* o aviso é complementar: se a leitura falhar, a tela segue sem ele */
  }
}
// Relê ao trocar de tela (no máximo a cada 5 minutos) e de tempos em tempos com a tela parada
const route = useRoute()
watch(() => route.path, () => { if (Date.now() - lidoEm > INTERVALO) ler() })
let relogio
onMounted(() => { ler(); relogio = setInterval(ler, INTERVALO) })
onBeforeUnmount(() => clearInterval(relogio))

const quando = (iso) => new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
</script>

<template>
  <div v-if="avisos.length || copia || captcha" class="aviso-atualizacao" role="status">
    <p v-if="captcha">
      <b>▲ O robô precisa de você.</b>
      <span>O SOC pediu a verificação por imagem em {{ quando(captcha.desde) }}.</span>
      <span>Resolva no Chrome do robô, na tela da VM: a leitura continua sozinha na próxima hora cheia.</span>
    </p>
    <p v-if="avisos.length">
      <b>▲ Dados atrasados.</b>
      <span v-for="a in avisos" :key="a.origem">{{ a.origem }}: {{ a.detalhe || `última atualização em ${quando(a.ultima)}` }}.</span>
      <span>É preciso rodar a rotina de novo.</span>
    </p>
    <p v-if="copia">
      <b>▲ Cópia de segurança atrasada.</b>
      <span>{{ copia.ultima ? `A última é de ${quando(copia.ultima)}.` : 'Não há uma cópia completa guardada.' }}</span>
      <span>Confira o registro da cópia na VM.</span>
    </p>
  </div>
</template>

<style scoped>
.aviso-atualizacao { padding: 10px 20px; font-size: 13px; background: var(--fundo-fff4d6); color: var(--texto-8a5c00); border-bottom: 1px solid var(--borda-f0d58a); }
.aviso-atualizacao p { display: flex; flex-wrap: wrap; gap: 4px 10px; margin: 0; }
.aviso-atualizacao p + p { margin-top: 4px; }
</style>
