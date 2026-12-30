<script setup>
import { telaLiberada } from '../sessao.js'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import CartoesModulos from '../components/CartoesModulos.vue'
import FiltroPeriodo from '../components/FiltroPeriodo.vue'
import { dataBr, periodoDaRota } from '../periodo.js'

const props = defineProps({ codigo: String, unidade: String })
const route = useRoute()
const router = useRouter()

const periodo = computed(() => periodoDaRota(route.query))
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')

async function carregar() {
  carregando.value = true
  erro.value = ''
  try {
    dados.value = await api.unidade(props.codigo, props.unidade, periodo.value)
  } catch (e) {
    erro.value = e.message === 'Erro 404' ? 'Unidade não encontrada ou sem acesso para o seu usuário.' : e.message
  } finally {
    carregando.value = false
  }
}
watch([periodo, () => props.codigo, () => props.unidade], carregar, { immediate: true })

// Cartões que abrem a tela do módulo, já filtrada nesta unidade
// Cartões só viram link para telas liberadas no perfil de acesso
const TELA_DO_LINK = { '/exames': 'exames', '/epi': 'epi', '/treinamentos': 'treinamentos', '/questionarios': 'questionarios', '/atestados': 'atestados' }
const linksPermitidos = computed(() => Object.fromEntries(Object.entries(linksModulos.value)
  .filter(([, rota]) => telaLiberada(TELA_DO_LINK[rota.path]))))
const linksModulos = computed(() => {
  const query = { empresa: props.codigo, unidade: props.unidade, inicio: periodo.value.inicio, fim: periodo.value.fim }
  return { exames: { path: '/exames', query }, epi: { path: '/epi', query }, estoque_epi: { path: '/epi', query },
    atestados: { path: '/atestados', query },
    treinamentos: { path: '/treinamentos', query }, questionarios: { path: '/questionarios', query } }
})

function mudarPeriodo(p) {
  router.replace({ query: { ...route.query, ...p } })
}
</script>

<template>
  <main class="pagina">
    <router-link :to="{ path: `/empresa/${codigo}`, query: { inicio: route.query.inicio, fim: route.query.fim, aba: 'unidades' } }" class="voltar">
      ← Unidades{{ dados?.empresa ? ' de ' + dados.empresa.nome : '' }}
    </router-link>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !dados" class="fraco">Carregando…</p>

    <template v-if="dados">
      <div class="cabecalho">
        <div>
          <h1>{{ dados.unidade.nome }}</h1>
          <p class="subtitulo">
            Unidade {{ dados.unidade.codigo }}<template v-if="dados.unidade.cnpj"> · CNPJ {{ dados.unidade.cnpj }}</template><template v-if="dados.unidade.cidade"> · {{ dados.unidade.cidade }}<template v-if="dados.unidade.uf">/{{ dados.unidade.uf }}</template></template><template v-if="!dados.unidade.ativa"> · inativa</template>
          </p>
        </div>
        <FiltroPeriodo :inicio="periodo.inicio" :fim="periodo.fim" @mudar="mudarPeriodo" />
      </div>

      <section class="grade-kpi" :class="{ atualizando: carregando }">
        <div class="cartao kpi">
          <div class="rotulo">Módulos em uso</div>
          <div class="valor">{{ dados.vitalidade }} <small>de {{ dados.total_modulos }}</small></div>
          <div class="nota">movimento nos últimos {{ dados.regua.atencao }} dias</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Módulos já usados alguma vez</div>
          <div class="valor">{{ dados.amplitude }} <small>de {{ dados.total_modulos }}</small></div>
          <div class="nota">qualquer registro até {{ dataBr(dados.fim) }}</div>
        </div>
      </section>

      <CartoesModulos :class="{ atualizando: carregando }" :modulos="dados.modulos" :situacao="dados.situacao" :meses="dados.meses"
                      :links="linksPermitidos" />
    </template>
  </main>
</template>

<style scoped>
.voltar { display: inline-block; margin-bottom: 12px; font-size: 13px; }
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.grade-kpi { margin-bottom: 16px; }
.atualizando { opacity: 0.6; transition: opacity .2s; }
</style>
