import { createRouter, createWebHistory } from 'vue-router'
import { atualizarSessaoSePreciso, carregarSessao, ROTA_DA_TELA, sessao, telaLiberada } from './sessao.js'
import Login from './views/Login.vue'
import Inicio from './views/Inicio.vue'
import Painel from './views/Painel.vue'
import Exames from './views/Exames.vue'
import Convocacao from './views/Convocacao.vue'
import EnvioConvocacao from './views/EnvioConvocacao.vue'
import InCompany from './views/InCompany.vue'
import Epi from './views/Epi.vue'
import Treinamentos from './views/Treinamentos.vue'
import Questionarios from './views/Questionarios.vue'
import Vidas from './views/Vidas.vue'
import Implantacao from './views/Implantacao.vue'
import Relatorio from './views/Relatorio.vue'
import Empresa from './views/Empresa.vue'
import Unidade from './views/Unidade.vue'
import UsuariosSoc from './views/UsuariosSoc.vue'
import EmitirCertificado from './views/EmitirCertificado.vue'
import DeclaracaoCurso from './views/DeclaracaoCurso.vue'
import CursosLayouts from './views/CursosLayouts.vue'
import Contatos from './views/Contatos.vue'
import TrocarSenha from './views/TrocarSenha.vue'
import SemAcesso from './views/SemAcesso.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/entrar', component: Login, meta: { publica: true } },
    { path: '/trocar-senha', component: TrocarSenha },
    { path: '/sem-acesso', component: SemAcesso },
    // meta.tela: a tela que o perfil de acesso precisa liberar (core/acesso.py)
    { path: '/', component: Inicio, meta: { tela: 'inicio' } },
    { path: '/adocao', component: Painel, meta: { tela: 'adocao' } },
    { path: '/exames', component: Exames, meta: { tela: 'exames' } },
    { path: '/convocacao', component: Convocacao, meta: { tela: 'convocacao' } },
    { path: '/envio-convocacao', component: EnvioConvocacao, meta: { tela: 'envio_convocacao' } },
    { path: '/in-company', component: InCompany, meta: { tela: 'in_company', equipe: true } },
    { path: '/epi', component: Epi, meta: { tela: 'epi' } },
    { path: '/riscos', component: () => import('./views/RiscosPorUnidade.vue'), meta: { tela: 'riscos', equipe: true } },
    { path: '/atestados', component: () => import('./views/Atestados.vue'), meta: { tela: 'atestados' } },
    { path: '/treinamentos', component: Treinamentos, meta: { tela: 'treinamentos' } },
    { path: '/questionarios', component: Questionarios, meta: { tela: 'questionarios' } },
    // Só para a equipe e só para quem tiver a tela liberada no acesso
    { path: '/treinamentos/registrar', component: () => import('./homologacao/RegistrarTreinamento.vue'),
      meta: { tela: 'registro_treinamento', equipe: true } },
    { path: '/treinamentos/consultar', component: () => import('./homologacao/ConsultarTreinamentos.vue'),
      meta: { tela: 'consulta_treinamentos', equipe: true } },
    { path: '/operacao/acompanhamento', component: () => import('./homologacao/Acompanhamento.vue'),
      meta: { tela: 'ficha_unidade', equipe: true } },
    // Presença em treinamento (planilha do Suporte): sem empresa, então "Minha carteira" não se aplica
    { path: '/treinamentos/painel', component: () => import('./views/PainelTreinamentos.vue'),
      meta: { tela: 'presenca_painel', equipe: true, semCarteira: 'a planilha do Suporte não é separada por empresa' } },
    { path: '/treinamentos/relatorios', component: () => import('./views/RelatorioPresenca.vue'),
      meta: { tela: 'presenca_relatorio', equipe: true, semCarteira: 'a planilha do Suporte não é separada por empresa' } },
    // Só o superusuário (a API também confere)
    { path: '/seguranca/acessos', component: () => import('./views/RegistroAcessos.vue'), meta: { superusuario: true, semCarteira: 'o registro mostra todas as empresas' } },
    { path: '/vidas', component: Vidas, meta: { tela: 'vidas' } },
    { path: '/vidas/conciliacao', component: () => import('./views/ConciliacaoVidas.vue'), meta: { tela: 'vidas', semCarteira: 'a conciliação compara a planilha inteira' } },
    { path: '/implantacao', component: Implantacao, meta: { tela: 'implantacao' } },
    { path: '/usuarios-soc', component: UsuariosSoc, meta: { tela: 'usuarios' } },
    { path: '/contatos', component: Contatos, meta: { tela: 'contatos', equipe: true } },
    { path: '/relatorio', component: Relatorio, meta: { tela: 'relatorio' } },
    // Certificação Geral (só a equipe; a API também confere)
    { path: '/certificado-individual', component: EmitirCertificado, props: { coletivo: false }, meta: { tela: 'certificacao', equipe: true, semCarteira: 'a certificação não é separada por empresa' } },
    { path: '/certificados-coletivos', component: EmitirCertificado, props: { coletivo: true }, meta: { tela: 'certificacao', equipe: true, semCarteira: 'a certificação não é separada por empresa' } },
    { path: '/declaracao-curso', component: DeclaracaoCurso, meta: { tela: 'certificacao', equipe: true, semCarteira: 'a certificação não é separada por empresa' } },
    { path: '/cursos-layouts', component: CursosLayouts, meta: { tela: 'certificacao', equipe: true, semCarteira: 'a certificação não é separada por empresa' } },
    // Pelo menu lateral: abre sem empresa e a empresa se escolhe na própria tela
    { path: '/empresa', component: Empresa, meta: { tela: 'adocao' } },
    { path: '/empresa/:codigo', component: Empresa, props: true, meta: { tela: 'adocao' } },
    { path: '/empresa/:codigo/unidade/:unidade', component: Unidade, props: true, meta: { tela: 'adocao' } },
    { path: '/:caminho(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (destino) => {
  if (!sessao.carregada) await carregarSessao()
  else if (sessao.autenticado) await atualizarSessaoSePreciso().catch(() => {})
  if (!destino.meta.publica && !sessao.autenticado) return { path: '/entrar', query: { voltar: destino.fullPath } }
  // Senha temporária: só a tela de troca abre (o servidor também bloqueia). Sem troca pendente, ela não abre.
  if (!destino.meta.publica && sessao.trocar_senha) return destino.path === '/trocar-senha' ? true : { path: '/trocar-senha' }
  if (destino.path === '/trocar-senha') return { path: '/' }
  if (destino.path === '/sem-acesso' && sessao.telas.length) return { path: '/' }
  if (destino.meta.equipe && !sessao.equipe) return false
  if (destino.meta.superusuario && !sessao.superusuario) return false
  // Tela não liberada no perfil: vai para a primeira tela liberada (ou fica sem nenhuma, se o perfil não liberar nada)
  if (!destino.meta.publica && !telaLiberada(destino.meta.tela)) {
    const primeira = sessao.telas.map((t) => ROTA_DA_TELA[t]).find(Boolean)
    if (primeira && primeira !== destino.path) return { path: primeira }
    return primeira ? false : { path: '/sem-acesso' }
  }
})

export default router
