import { reactive } from 'vue'
import { api } from './api.js'

// Estado do login compartilhado entre as telas
// `telas`: chaves das telas liberadas pelo perfil de acesso (core/acesso.py no backend)
// `permissoes`: {tela: [ações]}; o site só mostra os botões do que a pessoa pode fazer (o servidor também confere)
// `trocar_senha`: senha temporária; enquanto for verdadeiro só a tela de troca abre
const SEM_LOGIN = { autenticado: false, usuario: '', equipe: false, superusuario: false, so_unidades: false, telas: [], permissoes: {}, enviar_email: false, foto: null, trocar_senha: false, carteiras: [], carteira_unidades: 0 }
export const sessao = reactive({ carregada: false, ...SEM_LOGIN })

export async function encerrarSessao() {
  await api.sair()
  Object.assign(sessao, SEM_LOGIN, { telas: [] })
}

// Tela de cada rota (a ordem é a do menu: a primeira liberada é para onde vai quem cai numa tela bloqueada)
export const ROTA_DA_TELA = {
  inicio: '/', adocao: '/adocao', relatorio: '/relatorio',
  registro_treinamento: '/treinamentos/registrar', consulta_treinamentos: '/treinamentos/consultar',
  presenca_painel: '/treinamentos/painel', presenca_relatorio: '/treinamentos/relatorios',
  ficha_unidade: '/operacao/acompanhamento', vidas: '/vidas', implantacao: '/implantacao',
  exames: '/exames', convocacao: '/convocacao', envio_convocacao: '/envio-convocacao', in_company: '/in-company', epi: '/epi', questionarios: '/questionarios', treinamentos: '/treinamentos', usuarios: '/usuarios-soc',
  certificacao: '/certificado-individual', atestados: '/atestados', contatos: '/contatos',
}

export function telaLiberada(tela) {
  return !tela || sessao.telas.includes(tela)
}

// Ação liberada na tela: 'inclusao', 'alteracao', 'exclusao' ou 'exportar'
export function pode(tela, acao) {
  return !!sessao.permissoes?.[tela]?.includes(acao)
}

export function podeDescartarDuplicidade() {
  return pode('vidas', 'inclusao') || pode('convocacao', 'inclusao')
}

export async function carregarSessao() {
  Object.assign(sessao, await api.sessao(), { carregada: true, lidaEm: Date.now() })
  return sessao
}

// Perfil mudado na Administração vale sem sair e entrar de novo: relê a sessão se passou meio minuto
export async function atualizarSessaoSePreciso(intervalo = 30000) {
  if (!sessao.lidaEm || Date.now() - sessao.lidaEm > intervalo) await carregarSessao()
}
