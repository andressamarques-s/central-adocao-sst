<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { carteiraLigada, ligarCarteira } from './carteira.js'
import AvisoAtualizacao from './components/AvisoAtualizacao.vue'
import BarraTopo from './components/BarraTopo.vue'
import FaixaManutencao from './components/FaixaManutencao.vue'
import IconeMenu from './components/IconeMenu.vue'
import { atualizarSessaoSePreciso, ROTA_DA_TELA, sessao, telaLiberada } from './sessao.js'

const route = useRoute()
const router = useRouter()

// Menu recolhido (só ícones): lembrado neste navegador
function lerRecolhido() {
  try { return localStorage.getItem('menu-recolhido') === '1' } catch { return false }
}
const recolhido = ref(lerRecolhido())
watch(recolhido, (valor) => { try { localStorage.setItem('menu-recolhido', valor ? '1' : '0') } catch { /* sem armazenamento */ } })

// Mesma organização dos cartões da tela inicial. Cada grupo é uma seção que abre e fecha (accordion).
const INICIO = { para: '/', rotulo: 'Início', icone: 'inicio', exato: true, tela: 'inicio' }
const GRUPOS = [
  { grupo: 'Homologação', icone: 'grafico', itens: [
    { para: '/adocao', rotulo: 'Acompanhamento', icone: 'pasta', tela: 'adocao' },
    { para: '/empresa', rotulo: 'Empresa', icone: 'edificio', prefixos: ['/empresa'], tela: 'adocao' },
    { para: '/relatorio', rotulo: 'Relatório', icone: 'documento', tela: 'relatorio' },
    { para: '/operacao/acompanhamento', rotulo: 'Ficha da unidade', icone: 'bandeira', tela: 'ficha_unidade', equipe: true },
  ] },
  { grupo: 'Enfermagem do trabalho', icone: 'cruz', itens: [
    { para: '/exames', rotulo: 'Exames', icone: 'cruz', tela: 'exames' },
    { para: '/convocacao', rotulo: 'Convocação', icone: 'relogio', tela: 'convocacao' },
    { para: '/envio-convocacao', rotulo: 'Envio às unidades', icone: 'carta', tela: 'envio_convocacao', equipe: true },
    { para: '/in-company', rotulo: 'Exames in company', icone: 'edificio', tela: 'in_company', equipe: true },
    { para: '/atestados', rotulo: 'Atestados', icone: 'documento', tela: 'atestados' },
  ] },
  { grupo: 'Suporte de sistemas', icone: 'fone', itens: [
    { para: '/usuarios-soc', rotulo: 'Usuários do SOC', icone: 'usuario', tela: 'usuarios', equipe: true },
    { para: '/vidas', rotulo: 'Vidas ativas', icone: 'circulo', tela: 'vidas' },
    { para: '/implantacao', rotulo: 'Implantação e suporte', icone: 'bandeira', tela: 'implantacao' },
    { para: '/treinamentos/registrar', rotulo: 'Registrar treinamento', icone: 'livro', tela: 'registro_treinamento', equipe: true },
    { para: '/treinamentos/consultar', rotulo: 'Consultar treinamentos', icone: 'documento', tela: 'consulta_treinamentos', equipe: true },
  ] },
  { grupo: 'Contatos', icone: 'carta', itens: [
    { para: '/contatos', rotulo: 'Contatos das unidades', icone: 'carta', tela: 'contatos', equipe: true },
  ] },
  { grupo: 'Análise NR1', icone: 'prancheta', itens: [
    { para: '/questionarios', rotulo: 'Questionários', icone: 'menu', tela: 'questionarios' },
  ] },
  { grupo: 'Segurança do Trabalho', icone: 'escudo', itens: [
    { para: '/epi', rotulo: 'EPI', icone: 'escudo', tela: 'epi' },
    { para: '/riscos', rotulo: 'Riscos por unidade', icone: 'escudo', tela: 'riscos', equipe: true },
    { para: '/treinamentos', rotulo: 'Treinamentos SOC', icone: 'livro', tela: 'treinamentos', exato: true },
  ] },
  { grupo: 'Certificação Geral', icone: 'certificado', itens: [
    { para: '/certificado-individual', rotulo: 'Certificado Individual', icone: 'certificado', tela: 'certificacao', equipe: true },
    { para: '/certificados-coletivos', rotulo: 'Certificados Coletivos', icone: 'grupo', tela: 'certificacao', equipe: true },
    { para: '/declaracao-curso', rotulo: 'Declaração de curso', icone: 'declaracao', tela: 'certificacao', equipe: true },
    { para: '/cursos-layouts', rotulo: 'Cursos e layouts', icone: 'livro', tela: 'certificacao', equipe: true },
    { para: '/treinamentos/painel', rotulo: 'Painel de presença', icone: 'grafico', tela: 'presenca_painel', equipe: true },
    { para: '/treinamentos/relatorios', rotulo: 'Relatório de presença em treinamentos', icone: 'documento', tela: 'presenca_relatorio', equipe: true },
  ] },
  { grupo: 'Auditoria', icone: 'auditoria', itens: [
    { para: '/seguranca/acessos', rotulo: 'Registro de acessos', icone: 'auditoria', superusuario: true },
  ] },
  // Pelo menu, as telas abrem com todas as empresas; a empresa se escolhe no filtro da tela.
  // Vacinação não tem item no menu: abre pelos cartões da empresa/unidade.
]

window.addEventListener('focus', () => { if (sessao.autenticado) atualizarSessaoSePreciso().catch(() => {}) })
// Senha redefinida pela Administração com a pessoa já dentro: sai da tela atual para a troca
watch(() => sessao.trocar_senha, (pendente) => { if (pendente) router.replace('/trocar-senha') })
watch(() => sessao.telas, () => {
  if (sessao.autenticado && route.meta.tela && !telaLiberada(route.meta.tela)) {
    const primeira = sessao.telas.map((t) => ROTA_DA_TELA[t]).find(Boolean)
    if (primeira) router.replace(primeira)
  }
})

// Só as telas liberadas no perfil de acesso; o grupo some quando fica sem nenhum item
const liberado = (item) => telaLiberada(item.tela) && (!item.equipe || sessao.equipe) && (!item.superusuario || sessao.superusuario)
const inicioVisivel = computed(() => (liberado(INICIO) ? INICIO : null))
const gruposVisiveis = computed(() =>
  GRUPOS.map((g) => ({ ...g, itens: g.itens.filter(liberado) })).filter((g) => g.itens.length))
const primeiraRota = computed(() => inicioVisivel.value?.para || gruposVisiveis.value[0]?.itens[0]?.para || '/')

function ativo(item) {
  if (item.exato) return route.path === item.para
  return (item.prefixos || [item.para]).some((p) => route.path.startsWith(p))
}

// Seções abertas: lembradas neste navegador; a seção da tela atual sempre abre
function lerAbertos() {
  try { return JSON.parse(localStorage.getItem('menu-grupos-abertos') || '[]') } catch { return [] }
}
const abertos = ref(lerAbertos())
watch(abertos, (valor) => { try { localStorage.setItem('menu-grupos-abertos', JSON.stringify(valor)) } catch { /* sem armazenamento */ } }, { deep: true })
watch(() => [route.path, gruposVisiveis.value], () => {
  const atual = gruposVisiveis.value.find((g) => g.itens.some(ativo))
  if (atual && !abertos.value.includes(atual.grupo)) abertos.value = [...abertos.value, atual.grupo]
}, { immediate: true })
const aberto = (g) => abertos.value.includes(g.grupo)
function alternar(g) {
  abertos.value = aberto(g) ? abertos.value.filter((x) => x !== g.grupo) : [...abertos.value, g.grupo]
}
const idGrupo = (g) => 'menu-' + g.grupo.toLowerCase().normalize('NFD').replace(/[^a-z0-9]+/g, '-')

// Menu recolhido: um ícone por área; o clique abre ao lado a lista das telas daquela área
const painel = ref(null)  // { grupo, topo, esquerda }
function abrirPainel(g, evento) {
  if (painel.value?.grupo === g.grupo) { painel.value = null; return }
  const caixa = evento.currentTarget.getBoundingClientRect()
  const altura = 44 + g.itens.length * 38  // para o painel não passar do fim da janela
  painel.value = { grupo: g.grupo, topo: Math.max(8, Math.min(caixa.top, window.innerHeight - altura - 8)), esquerda: caixa.right + 18 }
  if (evento.detail === 0) nextTick(() => document.querySelector('.painel-item')?.focus())  // aberto pelo teclado
}
const grupoDoPainel = computed(() => gruposVisiveis.value.find((g) => g.grupo === painel.value?.grupo))
const fecharPainel = () => { painel.value = null }
watch(() => [route.path, recolhido.value], fecharPainel)
window.addEventListener('resize', fecharPainel)
window.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || !painel.value) return
  const botao = document.querySelector(`.botao-area[aria-label="${painel.value.grupo}"]`)
  fecharPainel()
  botao?.focus()
})
window.addEventListener('click', (e) => { if (!e.target.closest('.painel-area, .botao-area')) fecharPainel() })

// Barra do topo: onde a pessoa está e as telas que a pesquisa pode abrir (as mesmas do menu)
const telas = computed(() => [
  ...(inicioVisivel.value ? [{ ...inicioVisivel.value, grupo: '' }] : []),
  ...gruposVisiveis.value.flatMap((g) => g.itens.map((i) => ({ ...i, grupo: g.grupo }))),
])
const caminho = computed(() => {
  const atual = telas.value.find(ativo)
  return atual ? [atual.grupo, atual.rotulo].filter(Boolean) : []
})
</script>

<template>
  <div v-if="sessao.autenticado && !sessao.trocar_senha" class="app" :class="{ recolhido }">
    <aside class="lateral">
      <button type="button" class="recolher" :aria-label="recolhido ? 'Expandir menu' : 'Recolher menu'"
              :title="recolhido ? 'Expandir menu' : 'Recolher menu'" :aria-expanded="!recolhido" @click="recolhido = !recolhido">
        <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M3 5h14M3 10h14M3 15h14" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" fill="none"/></svg>
      </button>
      <router-link :to="primeiraRota" class="logo" aria-label="Início">
        <img class="simbolo" src="/imagens/simbolo-menu-branco.png" alt="" width="46" height="46" />
        <img class="marca-completa" src="/imagens/marca-menu-branca.png" alt="" />
        <span class="textos"><span class="nome">Central de Homologações</span></span>
      </router-link>
      <label v-if="sessao.carteiras?.length" class="carteira" :class="{ ligada: carteiraLigada() }"
             :title="'Mostrar só as empresas e unidades de: ' + sessao.carteiras.join(', ')">
        <span class="rotulo">Minha carteira<small>{{ sessao.carteira_unidades }} {{ sessao.carteira_unidades === 1 ? 'unidade' : 'unidades' }}</small></span>
        <input type="checkbox" role="switch" aria-label="Minha carteira" :checked="carteiraLigada()" @change="ligarCarteira($event.target.checked, route)" />
      </label>
      <nav class="menu" aria-label="Menu principal">
        <router-link v-if="inicioVisivel" :to="inicioVisivel.para" class="item" :class="{ ativo: ativo(inicioVisivel) }" :title="recolhido ? inicioVisivel.rotulo : ''">
          <span class="icone" aria-hidden="true"><IconeMenu :nome="inicioVisivel.icone" /></span><span class="rotulo">{{ inicioVisivel.rotulo }}</span>
        </router-link>
        <section v-for="g in gruposVisiveis" :key="g.grupo" class="secao">
          <button type="button" class="grupo" :aria-expanded="aberto(g)" :aria-controls="idGrupo(g)" @click="alternar(g)">
            <span>{{ g.grupo }}</span>
            <svg class="seta" :class="{ aberta: aberto(g) }" viewBox="0 0 20 20" width="14" height="14" aria-hidden="true"><path d="M5 8l5 5 5-5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>
          </button>
          <button v-if="recolhido" type="button" class="item botao-area" :class="{ ativo: g.itens.some(ativo), aberta: painel?.grupo === g.grupo }"
                  :title="painel ? '' : g.grupo" :aria-label="g.grupo" :aria-expanded="painel?.grupo === g.grupo" @click="abrirPainel(g, $event)">
            <span class="icone" aria-hidden="true"><IconeMenu :nome="g.icone" /></span>
          </button>
          <div :id="idGrupo(g)" class="itens" :class="{ fechado: !aberto(g) }">
            <router-link v-for="item in g.itens" :key="item.para" :to="item.para" class="item" :class="{ ativo: ativo(item) }" :title="recolhido ? item.rotulo : ''">
              <span class="icone" aria-hidden="true"><IconeMenu :nome="item.icone" /></span><span class="rotulo">{{ item.rotulo }}</span>
            </router-link>
          </div>
        </section>
      </nav>
    </aside>
    <nav v-if="recolhido && grupoDoPainel" class="painel-area" :style="{ top: painel.topo + 'px', left: painel.esquerda + 'px' }" :aria-label="grupoDoPainel.grupo">
      <div class="painel-titulo">{{ grupoDoPainel.grupo }}</div>
      <router-link v-for="item in grupoDoPainel.itens" :key="item.para" :to="item.para" class="painel-item" :class="{ ativo: ativo(item) }" @click="fecharPainel">
        <span class="icone" aria-hidden="true"><IconeMenu :nome="item.icone" /></span><span>{{ item.rotulo }}</span>
      </router-link>
    </nav>
    <div class="conteudo">
      <BarraTopo :caminho="caminho" :telas="telas" />
      <FaixaManutencao />
      <AvisoAtualizacao v-if="sessao.equipe" />
      <div v-if="carteiraLigada()" class="faixa-carteira" role="status">
        <span v-if="route.meta.semCarteira"><b>Minha carteira não filtra esta tela:</b> {{ route.meta.semCarteira }}.</span>
        <span v-else><b>Mostrando só a minha carteira</b> · {{ sessao.carteiras.join(', ') }}</span>
        <button type="button" @click="ligarCarteira(false, route)">Ver todas</button>
      </div>
      <router-view />
    </div>
  </div>
  <router-view v-else />
</template>

<style scoped>
/* A coluna azul vai até o fim da página, mesmo nas telas longas */
.app { --largura-menu: 248px; display: grid; grid-template-columns: var(--largura-menu) minmax(0, 1fr); min-height: 100vh; align-items: start;
  background: linear-gradient(to right, var(--marca) var(--largura-menu), var(--plano) var(--largura-menu)); }
.app.recolhido { --largura-menu: 76px; }
.lateral { position: sticky; top: 0; height: 100vh; overflow-y: auto; background: var(--marca); color: #fff;
  padding: 16px 14px 18px; display: flex; flex-direction: column; gap: 18px; }
.logo { background: rgba(255, 255, 255, .06); border: 1px solid rgba(255, 255, 255, .15); border-radius: 12px; padding: 12px 8px; display: flex; flex-direction: column; align-items: center; gap: 10px; }
.logo:hover { text-decoration: none; }
/* Menu aberto: marca completa; o símbolo sozinho fica para o menu recolhido e o celular */
.marca-completa { display: block; width: 100%; height: auto; }
.simbolo { display: none; flex-shrink: 0; width: 46px; height: 46px; }
.textos { display: flex; flex-direction: column; min-width: 0; line-height: 1.2; text-align: center; }
.logo .nome { font-size: 14px; font-weight: 500; color: #fff; }
.menu { display: flex; flex-direction: column; gap: 2px; }
.carteira { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 9px 10px; border: 1px solid rgba(255, 255, 255, .3); border-radius: 10px;
  font-size: 14px; font-weight: 600; cursor: pointer; }
.carteira.ligada { background: #fff; border-color: #fff; color: var(--marca-fixa); }
.carteira small { display: block; font-size: 11.5px; font-weight: 400; opacity: .8; }
/* Botão de ligar: a própria caixa desenhada como chave */
.carteira input { appearance: none; position: relative; width: 38px; height: 22px; flex-shrink: 0; margin: 0; padding: 0; border: 0; border-radius: 99px;
  background: rgba(255, 255, 255, .35); cursor: pointer; transition: background .15s; }
.carteira input::after { content: ''; position: absolute; top: 3px; left: 3px; width: 16px; height: 16px; border-radius: 50%; background: #fff; transition: transform .15s; }
.carteira input:checked { background: var(--apoio); }
.carteira input:checked::after { transform: translateX(16px); }
.recolhido .carteira { justify-content: center; padding: 9px 0; }
.faixa-carteira { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 16px; margin: 16px 28px 0;
  padding: 10px 14px; border: 1px solid var(--borda); border-left: 4px solid var(--apoio); border-radius: 10px; background: var(--apoio-fundo); font-size: 13px; }
.secao { display: flex; flex-direction: column; }
.itens { display: flex; flex-direction: column; gap: 2px; }
.itens.fechado { display: none; }
/* Título da seção: botão que abre/fecha o grupo */
.grupo { display: flex; align-items: center; justify-content: space-between; gap: 8px; width: 100%; border: none; border-radius: 8px; background: none;
  font-size: 11px; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; text-align: left; color: rgba(255, 255, 255, .6); padding: 12px 10px 6px; cursor: pointer; }
.grupo:hover { color: #fff; background: none; }
.grupo:focus-visible { outline: 2px solid var(--apoio); outline-offset: 1px; }
.seta { flex-shrink: 0; transition: transform .15s; }
.seta.aberta { transform: rotate(180deg); }
.item { display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 8px; color: rgba(255, 255, 255, .9); font-size: 14px; }
.item:hover { background: rgba(255, 255, 255, .1); text-decoration: none; }
.item.ativo { background: #fff; color: var(--marca-fixa); font-weight: 700; }
.item:focus-visible { outline: 2px solid var(--apoio); outline-offset: 1px; }
.icone { width: 18px; height: 18px; flex-shrink: 0; display: grid; place-items: center; }
.conteudo { min-width: 0; }
/* Ícone ☰ no início da barra: recolhe/expande o menu */
.recolher { all: unset; cursor: pointer; align-self: flex-end; display: grid; place-items: center; width: 32px; height: 32px;
  margin: -6px -4px -10px 0; border-radius: 8px; color: rgba(255, 255, 255, .8); }
.recolher:hover { background: rgba(255, 255, 255, .12); color: #fff; }
.recolher:focus-visible { outline: 2px solid var(--apoio); }

/* Recolhido: só o símbolo da logo e os ícones */
.recolhido .lateral { padding: 14px 10px; }
.recolhido .logo { padding: 8px; justify-content: center; }
.recolhido .simbolo { display: block; width: 36px; height: 36px; }
.recolhido .marca-completa { display: none; }
.recolhido .textos, .recolhido .rotulo, .recolhido .grupo { display: none; }
.recolhido .secao .itens { display: none; }  /* só o ícone da área; as telas ficam no painel */
.botao-area { width: 100%; border: none; background: none; cursor: pointer; }
.botao-area.aberta { background: rgba(255, 255, 255, .18); }
.botao-area.ativo { background: #fff; }
.painel-area { position: fixed; z-index: 40; min-width: 220px; display: flex; flex-direction: column; gap: 2px; padding: 8px;
  background: var(--superficie, #fff); border: 1px solid var(--borda); border-radius: 12px; box-shadow: 0 10px 30px rgba(0, 0, 0, .18); }
.painel-titulo { font-size: 11px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--texto-2); padding: 4px 10px 6px; }
.painel-item { display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 8px; font-size: 14px; color: var(--texto); }
.painel-item:hover { background: var(--apoio-fundo); text-decoration: none; }
.painel-item.ativo { background: var(--apoio-fundo); color: var(--destaque); font-weight: 700; }
.recolhido .recolher { align-self: center; margin: 0; }
.recolhido .item { justify-content: center; padding: 9px 0; }

@media (max-width: 860px) {
  .app { grid-template-columns: 1fr; background: var(--plano); }
  .lateral { position: static; height: auto; flex-direction: row; flex-wrap: wrap; align-items: center; padding: 12px 16px; }
  .logo { padding: 6px 8px; }
  .simbolo { display: block; }
  .marca-completa, .textos, .recolher { display: none; }
  .menu { flex-direction: row; flex-wrap: wrap; }
  .grupo { display: none; }
  .secao, .itens, .itens.fechado { display: contents; }  /* barra horizontal: sem accordion */
  .faixa-carteira { margin: 12px 16px 0; }
  .botao-area, .painel-area { display: none; }
  .recolhido .secao .itens { display: contents; }
}
</style>
