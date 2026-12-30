// O que as três telas de treinamento e homologação usam em comum
import { reactive, ref, watch } from 'vue'
import { api, NaoAutenticado } from '../api.js'

export const opcoes = reactive({ carregadas: false, erro: '', empresas: [], treinamentos: [], instrutores: [], areas: [],
  area: '', nome: '', niveis: [], pipeline: [], metodos: [], frentes: [], hoje: '' })

export const mensagemDe = (erro) => (erro instanceof NaoAutenticado ? 'Sua sessão venceu. Entre de novo.' : erro.message)

// Relido a cada tela aberta: o cadastro de treinamentos muda na Administração
export async function carregarOpcoes() {
  try {
    Object.assign(opcoes, await api.homOpcoes(), { carregadas: true, erro: '' })
  } catch (e) {
    opcoes.erro = mensagemDe(e)
  }
}

// Comprovante do treinamento: o mesmo que o servidor confere
export const TIPOS_DE_COMPROVANTE = '.png,.jpg,.jpeg,.pdf'
export function erroDoComprovante(arquivo) {
  if (!/\.(png|jpe?g|pdf)$/i.test(arquivo.name)) return 'O comprovante precisa ser uma imagem (PNG ou JPG) ou um PDF.'
  return arquivo.size > 10 * 1024 * 1024 ? 'O comprovante tem mais de 10 MB.' : ''
}

export const empresaPorCodigo = (codigo) => opcoes.empresas.find((e) => e.codigo === codigo)
export const nomeDaArea = (chave) => opcoes.areas.find((a) => a.chave === chave)?.nome || ''

// Unidades da empresa escolhida; `empresa` é uma função que devolve o código
// (a resposta de uma empresa trocada no meio do caminho é ignorada)
export function useUnidades(empresa) {
  const unidades = ref([])
  watch(empresa, async (codigo) => {
    unidades.value = []
    if (!codigo) return
    const lista = await api.homUnidades(codigo).catch(() => [])
    if (codigo === empresa()) unidades.value = lista
  }, { immediate: true })
  return unidades
}

// Mesma comparação de nomes do servidor: sem acento, maiúsculas e espaços simples
export const nomeBusca = (texto) => texto.normalize('NFKD').replace(/\p{M}/gu, '').replace(/\s+/g, ' ').trim().toUpperCase()

// Uso do SOC de cada módulo na ficha (core/frentes.py): rótulo e classe da cor
export const SITUACAO_USO = {
  ATIVO: ['Ativo', 'ativo'], ATENCAO: ['Atenção', 'atencao'], OCIOSO: ['Inativo', 'ocioso'], 'SEM MOVIMENTO': ['Sem registro', 'sem'],
  IMPLANTACAO: ['Em implantação', 'implantacao'], 'NAO SE APLICA': ['Não se aplica', 'fora'], 'SO EMPRESA': ['Sem dado por unidade', 'fora'],
  PENDENTE: ['Sem dado', 'fora'],
}
export const STATUS_UNIDADE = { ATIVO: ['Ativo', 'ok'], ATENCAO: ['Atenção', 'pendente'], OCIOSO: ['Inativo', 'ocioso'] }
const diaMes = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}` : '')
// "há 12 dias", "nenhum registro", "até 09/01"
export function quandoUsou(m) {
  if (m.situacao === 'IMPLANTACAO') return `até ${diaMes(m.implantacao_ate)}`
  if (m.dias === null || m.dias === undefined) return m.situacao === 'SEM MOVIMENTO' ? 'nenhum registro' : ''
  return m.dias === 0 ? 'hoje' : m.dias === 1 ? 'há 1 dia' : `há ${m.dias} dias`
}
export const NOME_DO_PAPEL = { suporte: 'Suporte', tecnico: 'Segurança', analista: 'Analista NR1', enfermeira: 'Enfermagem' }
