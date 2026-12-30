<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api.js'
import AlertaSemMovimento from '../components/AlertaSemMovimento.vue'
import AlertaVencimentos from '../components/AlertaVencimentos.vue'
import { sessao, telaLiberada } from '../sessao.js'

const dados = ref(null)
const erro = ref('')

onMounted(async () => {
  try {
    dados.value = await api.inicio()
  } catch (e) {
    erro.value = e.message
  }
})

// Cada card abre ao clicar no título e mostra as telas relacionadas
const abertos = ref([])
const aberto = (g) => abertos.value.includes(g.titulo)
const alternar = (g) => { abertos.value = aberto(g) ? abertos.value.filter((t) => t !== g.titulo) : [...abertos.value, g.titulo] }
const idCard = (g) => 'card-' + g.titulo.toLowerCase().normalize('NFD').replace(/[^a-z0-9]+/g, '-')

const saudacao = computed(() => {
  const hora = new Date().getHours()
  return hora < 12 ? 'Bom dia' : hora < 18 ? 'Boa tarde' : 'Boa noite'
})

const grupos = computed(() => [
  { titulo: 'Homologação', icone: '▤', texto: 'Adoção dos módulos do SOC e relatórios para as empresas.',
    opcoes: [
      { tela: 'adocao', para: '/adocao', rotulo: 'Acompanhamento' },
      { tela: 'adocao', para: '/empresa', rotulo: 'Empresa' },
      { tela: 'relatorio', para: '/relatorio', rotulo: 'Relatório' },
      { tela: 'ficha_unidade', para: '/operacao/acompanhamento', rotulo: 'Ficha da unidade', equipe: true },
    ] },
  { titulo: 'Enfermagem do trabalho', icone: '✚', texto: 'Exames, convocação e envio às unidades.',
    opcoes: [
      { tela: 'exames', para: '/exames', rotulo: 'Exames' },
      { tela: 'convocacao', para: '/convocacao', rotulo: 'Convocação' },
      { tela: 'envio_convocacao', para: '/envio-convocacao', rotulo: 'Envio às unidades', equipe: true },
      { tela: 'in_company', para: '/in-company', rotulo: 'Exames in company', equipe: true },
      { tela: 'atestados', para: '/atestados', rotulo: 'Atestados' },
    ] },
  { titulo: 'Suporte de sistemas', icone: '⚑', texto: 'Usuários do SOC, vidas, implantação e treinamentos.',
    opcoes: [
      { tela: 'usuarios', para: '/usuarios-soc', rotulo: 'Usuários do SOC' },
      { tela: 'vidas', para: '/vidas', rotulo: 'Vidas ativas' },
      { tela: 'implantacao', para: '/implantacao', rotulo: 'Implantação e suporte' },
      { tela: 'registro_treinamento', para: '/treinamentos/registrar', rotulo: 'Registrar treinamento', equipe: true },
      { tela: 'consulta_treinamentos', para: '/treinamentos/consultar', rotulo: 'Consultar treinamentos', equipe: true },
    ] },
  { titulo: 'Contatos', icone: '✉', texto: 'Responsáveis e e-mails de cada unidade, usados nos envios.',
    opcoes: [{ tela: 'contatos', para: '/contatos', rotulo: 'Contatos das unidades', equipe: true }] },
  { titulo: 'Análise NR1', icone: '☰', texto: 'Questionários de saúde ocupacional.',
    opcoes: [{ tela: 'questionarios', para: '/questionarios', rotulo: 'Questionários' }] },
  { titulo: 'Segurança do Trabalho', icone: '◈', texto: 'Equipamentos de proteção individual e treinamentos.',
    opcoes: [
      { tela: 'epi', para: '/epi', rotulo: 'EPI' },
      { tela: 'treinamentos', para: '/treinamentos', rotulo: 'Treinamentos SOC' },
    ] },
  { titulo: 'Certificação Geral', icone: '✎', texto: 'Certificados e declarações de curso em PDF.',
    opcoes: [
      { tela: 'certificacao', para: '/certificado-individual', rotulo: 'Certificado Individual', equipe: true },
      { tela: 'certificacao', para: '/certificados-coletivos', rotulo: 'Certificados Coletivos', equipe: true },
      { tela: 'certificacao', para: '/declaracao-curso', rotulo: 'Declaração de curso', equipe: true },
      { tela: 'certificacao', para: '/cursos-layouts', rotulo: 'Cursos e layouts', equipe: true },
    ] },
]
  .map((g) => ({ ...g, opcoes: g.opcoes.filter((o) => telaLiberada(o.tela) && (!o.equipe || sessao.equipe)) }))  // tela oculta no perfil: a opção nem aparece
  .filter((g) => g.opcoes.length))  // grupo sem nenhuma opção liberada some
</script>

<template>
  <main class="pagina">
    <div class="cabecalho">
      <h1>{{ saudacao }}{{ sessao.usuario ? ', ' + sessao.usuario : '' }}</h1>
      <p class="subtitulo">Escolha o que deseja consultar. Os dados do SOC são atualizados todos os dias.</p>
    </div>
    <p v-if="erro" class="erro" role="alert">{{ erro }}</p>

    <div class="grade" :class="{ 'sem-alerta': !dados?.alerta && !dados?.sem_movimento }">
      <div class="sistemas">
        <section v-for="g in grupos" :key="g.titulo" class="sistema">
          <button type="button" class="topo" :aria-expanded="aberto(g)" :aria-controls="idCard(g)" @click="alternar(g)">
            <span class="icone" aria-hidden="true">{{ g.icone }}</span>
            <span class="titulo"><h3>{{ g.titulo }}</h3><svg class="seta" :class="{ aberta: aberto(g) }" viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><path d="M5 8l5 5 5-5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg></span>
            <span class="texto">{{ g.texto }}</span>
          </button>
          <div v-if="aberto(g)" :id="idCard(g)" class="opcoes">
            <router-link v-for="o in g.opcoes" :key="o.para" :to="o.para" class="opcao">
              <span>{{ o.rotulo }}</span>
              <span class="seta" aria-hidden="true">›</span>
            </router-link>
          </div>
        </section>
      </div>
      <div v-if="dados?.alerta || dados?.sem_movimento" class="alertas">
        <AlertaVencimentos v-if="dados.alerta" :alerta="dados.alerta" :link="{ path: '/convocacao' }" texto-link="Ver na Convocação de exames →" />
        <AlertaSemMovimento v-if="dados.sem_movimento" :alerta="dados.sem_movimento" />
      </div>
    </div>
  </main>
</template>

<style scoped>
.cabecalho { margin-bottom: 18px; }
.grade { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 400px); gap: 16px; align-items: start; }
.sistemas { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 14px; align-items: start; }
.sistema { border: 1px solid var(--borda); border-radius: 12px; padding: 18px; display: flex; flex-direction: column; gap: 6px; color: var(--texto); background: var(--superficie, #fff); }
.topo { all: unset; box-sizing: border-box; cursor: pointer; display: flex; flex-direction: column; gap: 6px; width: 100%; border-radius: 8px; }
.topo:focus-visible { outline: 2px solid var(--destaque); outline-offset: 4px; }
.topo:hover h3 { text-decoration: underline; }
.titulo { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.texto { font-size: 13px; color: var(--texto-2); }
.seta { color: var(--destaque); flex-shrink: 0; transition: transform .15s; }
.seta.aberta { transform: rotate(180deg); }
.icone { width: 40px; height: 40px; border-radius: 50%; background: var(--apoio-fundo); color: var(--destaque); display: grid; place-items: center; font-size: 19px; margin-bottom: 6px; }
.opcoes { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }
.opcao { display: flex; align-items: center; gap: 8px; padding: 10px 12px; border-radius: 10px; background: var(--apoio-fundo); color: var(--texto); font-size: 14px; }
.opcao > span:first-child { flex: 1; }
.opcao:hover { outline: 2px solid var(--apoio); text-decoration: none; }
.opcao .seta { color: var(--destaque); font-weight: 700; }
h3 { font-size: 15px; }
p { margin: 0; color: var(--texto-2); font-size: 13px; }
.grade.sem-alerta { grid-template-columns: 1fr; }
.alertas { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
@media (max-width: 1100px) { .grade { grid-template-columns: 1fr; } }
</style>
