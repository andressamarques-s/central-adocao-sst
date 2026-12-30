<script setup>
// Registro de acessos (só superusuário): quem entrou, consultou, exportou e mudou acessos. O que aparece aqui nunca
// traz o dado consultado, só a ação, a tela, a empresa e os filtros usados. Fonte: core/registro_acessos.py.
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import Autocompletar from '../components/Autocompletar.vue'
import FunilPainel from '../components/FunilPainel.vue'

const route = useRoute()
const router = useRouter()
const dados = ref(null)
const carregando = ref(false)
const erro = ref('')

const filtros = computed(() => ({
  pessoa: route.query.pessoa || '', acao: route.query.acao || '', empresa: route.query.empresa || '',
  o_que: route.query.o_que || '', detalhe: route.query.detalhe || '',
  de: route.query.de || '', ate: route.query.ate || '', pagina: route.query.pagina || '1',
}))

async function carregar() {
  carregando.value = true
  erro.value = ''
  try {
    dados.value = await api.acessos(filtros.value)
  } catch (e) {
    erro.value = e.message
  } finally {
    carregando.value = false
  }
}
watch(filtros, carregar, { immediate: true })

function mudar(campos) {
  router.replace({ query: { ...route.query, pagina: undefined, ...campos } })
}
function irPara(pagina) {
  router.replace({ query: { ...route.query, pagina: pagina > 1 ? String(pagina) : undefined } })
}
const filtrando = computed(() => !!(route.query.pessoa || route.query.acao || route.query.empresa || route.query.o_que || route.query.detalhe || route.query.de || route.query.ate))
const limparTudo = () => mudar({ pessoa: undefined, acao: undefined, empresa: undefined, o_que: undefined, detalhe: undefined, de: undefined, ate: undefined })
function baixar() {
  window.location.href = api.urlAcessosExcel(filtros.value)
}

const num = (v) => (v ?? 0).toLocaleString('pt-BR')
const dia = (iso) => new Date(iso).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric' })
const hora = (iso) => new Date(iso).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
const de = computed(() => filtros.value.de || dados.value?.de || '')
const ate = computed(() => filtros.value.ate || dados.value?.ate || '')
const primeira = computed(() => (dados.value ? (dados.value.pagina - 1) * dados.value.por_pagina + 1 : 0))
const ultima = computed(() => (dados.value ? Math.min(dados.value.total, dados.value.pagina * dados.value.por_pagina) : 0))
const lugar = (r) => [r.empresa_nome || r.empresa_codigo, r.unidade_nome || r.unidade_codigo].filter(Boolean).join(' · ')
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <h1>Registro de acessos</h1>
      <button type="button" :disabled="!dados?.total" @click="baixar">Exportar registro</button>
    </div>

    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>
    <p v-else-if="carregando && !dados" class="fraco">Carregando…</p>

    <template v-if="dados">
      <section class="grade-kpi">
        <div class="cartao kpi"><div class="valor">{{ num(dados.resumo.acoes) }}</div><div class="rotulo">ações hoje</div></div>
        <div class="cartao kpi"><div class="valor">{{ num(dados.resumo.exportacoes) }}</div><div class="rotulo">exportações hoje</div></div>
        <div class="cartao kpi"><div class="valor" :class="{ vermelho: dados.resumo.recusados }">{{ num(dados.resumo.recusados) }}</div><div class="rotulo">logins recusados hoje</div></div>
        <div class="cartao kpi"><div class="valor">{{ num(dados.resumo.pessoas) }}</div><div class="rotulo">pessoas ativas hoje</div></div>
      </section>

      <section class="cartao bloco" :class="{ atualizando: carregando }">
        <div v-if="filtrando" class="barra-filtro">
          <button type="button" class="limpar-tudo" @click="limparTudo">Limpar todos os filtros</button>
        </div>
        <div class="tabela-rolagem">
          <table class="tabela-azul">
            <thead><tr>
              <th :class="{ 'fx-ativo': filtros.de || filtros.ate }">Quando
                <FunilPainel rotulo="Quando" :ativo="!!(filtros.de || filtros.ate)" @limpar="mudar({ de: undefined, ate: undefined })">
                  <label><span>De</span><input type="date" :value="de" @change="mudar({ de: $event.target.value || undefined })" /></label>
                  <label><span>Até</span><input type="date" :value="ate" @change="mudar({ ate: $event.target.value || undefined })" /></label>
                </FunilPainel>
              </th>
              <th :class="{ 'fx-ativo': filtros.pessoa }">Quem
                <FunilPainel rotulo="Quem" :ativo="!!filtros.pessoa" @limpar="mudar({ pessoa: undefined })">
                  <label><span>Pessoa</span>
                    <Autocompletar :model-value="filtros.pessoa" :opcoes="dados.pessoas" vazio="Todas" rotulo="Pessoa"
                                   @update:model-value="(v) => mudar({ pessoa: v || undefined })" /></label>
                </FunilPainel>
              </th>
              <th :class="{ 'fx-ativo': filtros.acao }">Ação
                <FunilPainel rotulo="Ação" :ativo="!!filtros.acao" @limpar="mudar({ acao: undefined })">
                  <label><span>Ação</span>
                    <select :value="filtros.acao" @change="mudar({ acao: $event.target.value || undefined })">
                      <option value="">Todas</option><option v-for="a in dados.acoes" :key="a.valor" :value="a.valor">{{ a.rotulo }}</option>
                    </select></label>
                </FunilPainel>
              </th>
              <th :class="{ 'fx-ativo': filtros.o_que }">O quê
                <FunilPainel rotulo="O quê" :ativo="!!filtros.o_que" @limpar="mudar({ o_que: undefined })">
                  <label><span>Tela ou arquivo</span>
                    <Autocompletar :model-value="filtros.o_que" :opcoes="dados.telas" vazio="Todos" rotulo="Tela ou arquivo"
                                   @update:model-value="(v) => mudar({ o_que: v || undefined })" /></label>
                </FunilPainel>
              </th>
              <th :class="{ 'fx-ativo': filtros.empresa }">Empresa e unidade
                <FunilPainel rotulo="Empresa e unidade" :ativo="!!filtros.empresa" @limpar="mudar({ empresa: undefined })">
                  <label><span>Empresa</span>
                    <Autocompletar :model-value="filtros.empresa" :opcoes="dados.empresas" vazio="Todas" rotulo="Empresa"
                                   @update:model-value="(v) => mudar({ empresa: v || undefined })" /></label>
                </FunilPainel>
              </th>
              <th :class="{ 'fx-ativo': filtros.detalhe }">Detalhe
                <FunilPainel rotulo="Detalhe" :ativo="!!filtros.detalhe" @limpar="mudar({ detalhe: undefined })">
                  <label><span>Contém</span>
                    <input type="search" :value="filtros.detalhe" placeholder="Parte do texto" @change="mudar({ detalhe: $event.target.value.trim() || undefined })" /></label>
                </FunilPainel>
              </th>
            </tr></thead>
            <tbody>
              <tr v-for="r in dados.registros" :key="r.id">
                <td class="quando">{{ dia(r.quando) }}<span class="fraco detalhe">{{ hora(r.quando) }}</span></td>
                <td>{{ r.usuario || '—' }}<span class="fraco detalhe">{{ r.endereco }}</span></td>
                <td><span class="acao" :class="r.acao">{{ r.acao_rotulo }}</span></td>
                <td>{{ r.o_que }}</td>
                <td>{{ lugar(r) || '—' }}</td>
                <td class="fraco">{{ r.detalhe || '—' }}</td>
              </tr>
              <tr v-if="!dados.registros.length"><td colspan="6" class="fraco">Nada registrado com esse filtro.</td></tr>
            </tbody>
          </table>
        </div>
        <div v-if="dados.total" class="paginacao">
          <span class="fraco">{{ num(primeira) }} a {{ num(ultima) }} de {{ num(dados.total) }} registros</span>
          <span class="botoes">
            <button type="button" :disabled="dados.pagina <= 1" @click="irPara(dados.pagina - 1)">Anterior</button>
            <button type="button" :disabled="dados.pagina >= dados.paginas" @click="irPara(dados.pagina + 1)">Próxima</button>
          </span>
        </div>
      </section>
    </template>
  </main>
</template>

<style scoped>
.cabecalho { display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.bloco { margin-top: 16px; }
.atualizando { opacity: .6; transition: opacity .2s; }
.kpi .valor { color: var(--destaque); line-height: 1.1; }
.kpi .valor.vermelho { color: var(--erro); }
.kpi .rotulo { margin-top: 4px; }
.barra-filtro { margin-bottom: 8px; }
.limpar-tudo { background: none; border: 0; color: var(--destaque); font-size: 12px; font-weight: 600; padding: 3px 6px; }
.quando { white-space: nowrap; }
.detalhe { display: block; font-size: 12px; }
.acao { display: inline-block; border-radius: 99px; padding: 2px 10px; font-size: 12px; font-weight: 700; white-space: nowrap; }
.acao.exportou { background: #fff1d6; color: #8a5a00; }
.acao.abriu { background: var(--apoio-fundo); color: var(--destaque); }
.acao.entrou, .acao.saiu { background: #e6f4e6; color: #0a6e0a; }
.acao.recusado { background: #fbe6e6; color: #a82a2a; }
.acao.alterou_acesso { background: var(--calc-fundo); color: var(--calc); }
.paginacao { display: flex; justify-content: space-between; align-items: center; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--borda); font-size: 13px; }
.botoes { display: flex; gap: 8px; }
</style>
