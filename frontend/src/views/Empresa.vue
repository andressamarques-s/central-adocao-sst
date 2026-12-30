<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import Autocompletar from '../components/Autocompletar.vue'
import CartoesModulos from '../components/CartoesModulos.vue'
import FiltroPeriodo from '../components/FiltroPeriodo.vue'
import TabelaUnidades from '../components/TabelaUnidades.vue'
import { dataBr, periodoDaRota } from '../periodo.js'
import { pode, sessao, telaLiberada } from '../sessao.js'

const props = defineProps({ codigo: String })
const route = useRoute()
const router = useRouter()

const periodo = computed(() => periodoDaRota(route.query))
// Quem só tem algumas unidades (pelo acesso ou pela "Minha carteira") não tem a visão geral da empresa
const parcial = computed(() => empresas.value.find((e) => e.codigo === props.codigo)?.acesso === 'unidades')
const aba = computed(() => (sessao.so_unidades || parcial.value || route.query.aba === 'unidades' ? 'unidades' : 'geral'))
const geral = ref(null)
const unidades = ref(null)
const carregando = ref(false)
const erro = ref('')

// Seletor de empresa no topo (pelo menu lateral a tela abre sem empresa e a escolha é feita aqui)
const empresas = ref([])
const listaPronta = ref(false)  // sem a lista não dá para saber se a empresa abre inteira ou só por unidades
onMounted(async () => {
  try {
    empresas.value = (await api.empresas()).empresas
  } catch (e) {
    erro.value = e.message
  } finally {
    listaPronta.value = true
  }
})
function trocarEmpresa(codigo) {
  if (!codigo || codigo === props.codigo) return
  router.push({ path: `/empresa/${codigo}`, query: { inicio: route.query.inicio, fim: route.query.fim, aba: route.query.aba } })
}

async function carregar() {
  if (!listaPronta.value) return
  if (!props.codigo) {
    geral.value = unidades.value = null
    return
  }
  carregando.value = true
  erro.value = ''
  try {
    if (aba.value === 'geral') geral.value = await api.empresa(props.codigo, periodo.value)
    else unidades.value = await api.unidades(props.codigo, periodo.value)
  } catch (e) {
    erro.value = e.message === 'Erro 404' ? 'Empresa não encontrada ou sem acesso para o seu usuário.' : e.message
  } finally {
    carregando.value = false
  }
}
watch([periodo, aba, () => props.codigo, listaPronta], carregar, { immediate: true })

const atual = computed(() => (aba.value === 'geral' ? geral.value : unidades.value))
const nomeEmpresa = computed(() => geral.value?.empresa.nome || unidades.value?.empresa?.nome || '')
const temVisaoGeral = computed(() => !sessao.so_unidades && !parcial.value && unidades.value?.acesso !== 'unidades')

// Cartões que abrem a tela do módulo, já filtrada nesta empresa
// Cartões só viram link para telas liberadas no perfil de acesso
const TELA_DO_LINK = { '/exames': 'exames', '/epi': 'epi', '/treinamentos': 'treinamentos', '/questionarios': 'questionarios', '/atestados': 'atestados' }
const linksPermitidos = computed(() => Object.fromEntries(Object.entries(linksModulos.value)
  .filter(([, rota]) => telaLiberada(TELA_DO_LINK[rota.path]))))
const linksModulos = computed(() => {
  const query = { empresa: props.codigo, inicio: periodo.value.inicio, fim: periodo.value.fim }
  return { exames: { path: '/exames', query }, epi: { path: '/epi', query }, estoque_epi: { path: '/epi', query },
    atestados: { path: '/atestados', query },
    treinamentos: { path: '/treinamentos', query }, questionarios: { path: '/questionarios', query: { empresa: props.codigo, inicio: query.inicio, fim: query.fim } } }
})

// Tipo da empresa e módulos que se aplicam (só a equipe ajusta; a régua de adoção usa só os aplicáveis)
const TIPOS = { hospital: 'Hospital', sede: 'Sede administrativa' }
const config = ref(null)
const salvando = ref(false)
const avisoConfig = ref('')
watch(geral, (g) => {
  if (!g?.configuracao) { config.value = null; return }
  const c = g.configuracao
  config.value = { tipo: c.tipo, personalizar: c.modulos_aplicaveis !== null, modulos: new Set(c.modulos_aplicaveis ?? g.aplicaveis) }
})
const tipoEscolhido = computed(() => config.value?.tipo || geral.value?.configuracao?.tipo_padrao)
const todosModulos = computed(() => (geral.value?.modulos || []).filter((m) => !m.pendente))
function marcado(chave) {
  return config.value.personalizar ? config.value.modulos.has(chave)
    : geral.value.configuracao.modulos_do_tipo[tipoEscolhido.value].includes(chave)
}
function alternarModulo(chave) {
  const s = new Set(config.value.modulos)
  s.has(chave) ? s.delete(chave) : s.add(chave)
  config.value.modulos = s
}
function personalizar(ligar) {
  config.value.personalizar = ligar
  if (ligar) config.value.modulos = new Set(geral.value.configuracao.modulos_do_tipo[tipoEscolhido.value])
}
async function salvarConfig() {
  salvando.value = true
  avisoConfig.value = ''
  try {
    await api.configurarEmpresa(props.codigo, {
      tipo: config.value.tipo,
      modulos_aplicaveis: config.value.personalizar ? [...config.value.modulos] : null,
    })
    avisoConfig.value = 'Salvo. Os índices já usam os módulos novos.'
    await carregar()
  } catch (e) {
    avisoConfig.value = e.message
  } finally {
    salvando.value = false
  }
}

function mudarPeriodo(p) {
  router.replace({ query: { ...route.query, ...p } })
}
function mudarAba(nova) {
  router.replace({ query: { ...route.query, aba: nova === 'geral' ? undefined : nova } })
}
</script>

<template>
  <main class="pagina">
    <router-link v-if="codigo" :to="{ path: '/adocao', query: { inicio: route.query.inicio, fim: route.query.fim } }" class="voltar">← Adoção dos módulos</router-link>

    <template v-if="!codigo">
      <div class="cabecalho">
        <div>
          <h1>Empresa</h1>
          <p class="subtitulo">Escolha a empresa para ver a adoção dos módulos dela, a visão por unidade e a implantação.</p>
        </div>
      </div>
      <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
      <label class="cartao escolher">
        <span class="fraco">Empresa</span>
        <Autocompletar model-value="" :opcoes="empresas" vazio="Selecione…" rotulo="Empresa" @update:model-value="(v) => v && trocarEmpresa(v)" />
      </label>
    </template>

    <template v-else>
    <div class="cabecalho">
      <div>
        <h1>{{ nomeEmpresa || '…' }}</h1>
        <p class="subtitulo" v-if="geral && aba === 'geral'">
          <span class="tipo">{{ TIPOS[geral.empresa.tipo] }}</span>
          Código {{ geral.empresa.codigo }}<template v-if="geral.empresa.cnpj"> · CNPJ {{ geral.empresa.cnpj }}</template><template v-if="geral.empresa.uf"> · {{ geral.empresa.uf }}</template>
        </p>
        <p class="subtitulo" v-else-if="unidades">Código {{ unidades.empresa.codigo }}</p>
      </div>
      <router-link v-if="atual && telaLiberada('relatorio')" class="botao-relatorio"
                     :to="{ path: '/relatorio', query: { empresas: codigo, inicio: periodo.inicio, fim: periodo.fim } }">▤ Gerar relatório de adoção</router-link>
      <div class="acoes-topo">
        <label v-if="empresas.length > 1" class="trocar">
          <span class="fraco">Empresa</span>
          <Autocompletar :model-value="codigo" :opcoes="empresas" vazio="Trocar de empresa" rotulo="Trocar de empresa" sem-vazio @update:model-value="(v) => v && trocarEmpresa(v)" />
        </label>
        <FiltroPeriodo :inicio="periodo.inicio" :fim="periodo.fim" @mudar="mudarPeriodo" />
      </div>
    </div>

    <nav v-if="temVisaoGeral" class="abas" role="tablist">
      <button role="tab" :aria-selected="aba === 'geral'" :class="{ ativa: aba === 'geral' }" @click="mudarAba('geral')">Visão da empresa</button>
      <button role="tab" :aria-selected="aba === 'unidades'" :class="{ ativa: aba === 'unidades' }" @click="mudarAba('unidades')">Por unidade</button>
    </nav>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !atual" class="fraco">Carregando…</p>

    <template v-if="aba === 'geral' && geral">
      <section class="grade-kpi" :class="{ atualizando: carregando }">
        <div class="cartao kpi">
          <div class="rotulo">Módulos em uso</div>
          <div class="valor">{{ geral.vitalidade }} <small>de {{ geral.total_modulos }}</small></div>
          <div class="nota">movimento nos últimos {{ geral.regua.atencao }} dias</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Módulos já usados alguma vez</div>
          <div class="valor">{{ geral.amplitude }} <small>de {{ geral.total_modulos }}</small></div>
          <div class="nota">qualquer registro até {{ dataBr(geral.fim) }}</div>
        </div>
      </section>
      <CartoesModulos :class="{ atualizando: carregando }" :modulos="geral.modulos" :situacao="geral.situacao" :meses="geral.meses"
                      :links="linksPermitidos" />

      <section v-if="geral.implantacao || geral.chamados" class="cartao implantacao">
        <div class="cab-impl">
          <h2>Implantação e suporte</h2>
          <router-link v-if="telaLiberada('implantacao')" :to="{ path: '/implantacao', query: { empresa: codigo } }">Ver detalhes →</router-link>
        </div>
        <template v-if="geral.implantacao">
          <p class="fraco">{{ geral.implantacao.indicadores.unidades }} {{ geral.implantacao.indicadores.unidades === 1 ? 'unidade' : 'unidades' }} ·
            {{ geral.implantacao.indicadores.realizados }} de {{ geral.implantacao.indicadores.previstos }} treinamentos de implantação realizados
            ({{ Math.round(geral.implantacao.indicadores.realizados_pct || 0) }}%)<template v-if="geral.implantacao.indicadores.atrasados"> ·
            <b class="vermelho">{{ geral.implantacao.indicadores.atrasados }} atrasados</b></template></p>
          <div class="mods-impl">
            <div v-for="m in geral.implantacao.por_modulo" :key="m.chave" class="mod-impl">
              <span>{{ m.titulo }}</span>
              <div class="barra-impl">
                <i v-if="m.realizado" class="ok" :style="{ flex: m.realizado }">{{ m.realizado }}</i>
                <i v-if="m.atrasado" class="cr" :style="{ flex: m.atrasado }">{{ m.atrasado }}</i>
                <i v-if="m.previsto" class="az" :style="{ flex: m.previsto }">{{ m.previsto }}</i>
              </div>
            </div>
          </div>
          <p class="fraco legenda-impl"><i class="ok"></i>realizado <i class="cr"></i>previsto e atrasado <i class="az"></i>previsto</p>
        </template>
        <p v-if="geral.chamados" class="chamados-impl"><b>Chamados no período (interno):</b> {{ geral.chamados.chamados }} ·
          tempo mediano {{ geral.chamados.tempo_mediano >= 60 ? Math.floor(geral.chamados.tempo_mediano / 60) + 'h ' : '' }}{{ (geral.chamados.tempo_mediano ?? 0) % 60 }}min<template v-if="geral.chamados.categoria"> ·
          mais comum: {{ geral.chamados.categoria }}</template></p>
      </section>

      <details v-if="config && pode('adocao', 'alteracao')" class="cartao configuracao">
        <summary>Módulos que se aplicam a esta empresa <span class="fraco">({{ geral.total_modulos }} de {{ todosModulos.length }} · só a equipe vê)</span></summary>
        <p class="fraco">Os índices (em uso, já usados, medidor de utilização) e o relatório de adoção só consideram os módulos marcados.
          Os que não se aplicam não aparecem para a empresa.</p>
        <label class="campo">Tipo da empresa
          <select v-model="config.tipo">
            <option value="">Pelo nome: {{ TIPOS[geral.configuracao.tipo_padrao] }}</option>
            <option value="hospital">Hospital (14 módulos)</option>
            <option value="sede">Sede administrativa (10 módulos)</option>
          </select>
        </label>
        <label class="campo linha">
          <input type="checkbox" :checked="config.personalizar" @change="personalizar($event.target.checked)" />
          Ajustar os módulos desta empresa (em vez dos do tipo)
        </label>
        <ul class="lista-modulos">
          <li v-for="m in todosModulos" :key="m.chave">
            <label :class="{ desligado: !config.personalizar }">
              <input type="checkbox" :checked="marcado(m.chave)" :disabled="!config.personalizar" @change="alternarModulo(m.chave)" />
              {{ m.titulo }}
            </label>
          </li>
        </ul>
        <div class="acoes-config">
          <button type="button" class="primario" :disabled="salvando || (config.personalizar && !config.modulos.size)" @click="salvarConfig">
            {{ salvando ? 'Salvando…' : 'Salvar' }}</button>
          <span v-if="avisoConfig" class="fraco">{{ avisoConfig }}</span>
        </div>
      </details>
    </template>

    <template v-if="aba === 'unidades' && unidades">
      <section v-if="unidades.alcance !== null" class="grade-kpi" :class="{ atualizando: carregando }">
        <div class="cartao kpi">
          <div class="rotulo">Medidor de utilização</div>
          <div class="valor">{{ Math.round(unidades.alcance) }}%</div>
          <div class="nota">em média, quanto dos {{ unidades.total_modulos }} módulos por unidade cada unidade ativa usou no período</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Unidades ativas</div>
          <div class="valor">{{ unidades.unidades.filter((u) => u.ativa).length }}</div>
          <div class="nota">no cadastro do SOC</div>
        </div>
        <div class="cartao kpi">
          <div class="rotulo">Unidades sem nenhum módulo em uso</div>
          <div class="valor">{{ unidades.unidades.filter((u) => u.ativa && u.vitalidade === 0).length }}</div>
          <div class="nota">nada movimentado em {{ unidades.regua.atencao }} dias</div>
        </div>
      </section>
      <section class="cartao bloco" :class="{ atualizando: carregando }">
        <h2>Unidades</h2>
        <p class="subtitulo">
          Passe o mouse num ícone para ver o último movimento. Questionários: unidade = público do "Configurar link".
        </p>
        <TabelaUnidades :dados="unidades" />
      </section>
    </template>
    </template>
  </main>
</template>

<style scoped>
.voltar { display: inline-block; margin-bottom: 12px; font-size: 13px; }
.cabecalho { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; margin-bottom: 12px; }
.acoes-topo { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; flex-basis: 100%; }
.trocar, .escolher { display: flex; align-items: center; gap: 6px; font-size: 13px; }
/* O campo divide a largura com a palavra "Empresa" e não passa por cima do botão do relatório */
.trocar { flex: 0 1 380px; }
.trocar :deep(.autocompletar) { flex: 1; min-width: 0; }
.escolher { max-width: 520px; }
.escolher :deep(.autocompletar) { flex: 1; min-width: 0; max-width: none; }
.botao-relatorio { border: 1px solid var(--destaque); color: var(--destaque); font-weight: 700; padding: 7px 12px; border-radius: 8px; font-size: 13px; white-space: nowrap; margin-left: auto; }
.botao-relatorio:hover { background: var(--marca); color: #fff; text-decoration: none; }
.abas { display: flex; gap: 4px; border-bottom: 1px solid var(--grade); margin-bottom: 16px; }
.abas button { border: none; border-bottom: 2px solid transparent; border-radius: 0; background: none; padding: 8px 12px; color: var(--texto-2); font-weight: 500; }
.abas button.ativa { border-bottom-color: var(--destaque); color: var(--texto); font-weight: 600; }
.grade-kpi { margin-bottom: 16px; }
.bloco { margin-top: 0; }
.atualizando { opacity: 0.6; transition: opacity .2s; }
.tipo { display: inline-block; background: var(--superficie-2); color: var(--destaque); font-size: 11px; font-weight: 700; letter-spacing: .04em;
  text-transform: uppercase; padding: 2px 9px; border-radius: 999px; margin-right: 6px; }
.configuracao { margin-top: 16px; }
.implantacao { margin-top: 16px; }
.cab-impl { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; }
.cab-impl h2 { font-size: 16px; }
.implantacao p { margin: 6px 0 0; font-size: 13px; }
.vermelho { color: var(--st-ocioso); }
.mods-impl { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 6px 24px; margin-top: 10px; }
.mod-impl { display: grid; grid-template-columns: 170px 1fr; gap: 8px; align-items: center; font-size: 13px; }
.barra-impl { display: flex; height: 18px; border-radius: 5px; overflow: hidden; background: var(--superficie-2); }
.barra-impl i, .legenda-impl i { font-style: normal; font-size: 11px; font-weight: 700; color: #fff; display: flex; align-items: center; justify-content: center; min-width: 22px; }
.legenda-impl i { display: inline-block; width: 10px; height: 10px; min-width: 0; border-radius: 3px; margin: 0 4px 0 10px; vertical-align: -1px; }
.ok { background: #1f9d45; } .cr { background: #d64545; } .az { background: #7fa7c9; }
.chamados-impl { border-top: 1px solid var(--grade); padding-top: 8px; margin-top: 10px !important; }
.configuracao summary { cursor: pointer; font-weight: 700; }
.configuracao p { margin: 10px 0; font-size: 13px; }
.campo { display: flex; flex-direction: column; gap: 4px; font-size: 13px; font-weight: 600; margin: 10px 0; max-width: 360px; }
.campo.linha { flex-direction: row; align-items: center; gap: 8px; font-weight: 500; max-width: none; }
.lista-modulos { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 4px 12px; }
.lista-modulos label { display: flex; gap: 8px; align-items: center; font-size: 13px; padding: 3px 0; cursor: pointer; }
.lista-modulos label.desligado { color: var(--texto-2); cursor: default; }
.acoes-config { display: flex; gap: 12px; align-items: center; margin-top: 12px; }
</style>
