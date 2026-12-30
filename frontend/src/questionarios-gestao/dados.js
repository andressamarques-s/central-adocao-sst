// Listas e regras do acompanhamento dos questionários. As listas têm de bater com as do servidor (core/models.py).
import { hojeIso } from '../periodo.js'

export const SITUACOES = { 'EM ANDAMENTO': ['Em andamento', 'at'], ENCERRADO: ['Encerrado', 'cz'], PREVISTO: ['Previsto', 'az'] }
export const VALIDACAO = ['Não verificado', 'Em verificação', 'Validado', 'Inconsistência identificada']
export const REAPLICACAO = ['Não avaliado', 'Não necessária', 'Reaplicação necessária', 'Reaplicação realizada']
export const STATUS_PROCESSO = ['A iniciar', 'Sensibilização', 'Em aplicação', 'Em análise', 'Plano de ação', 'Concluído']
export const PLANO_ACAO = ['Não iniciado', 'Em andamento', 'Preventivo', 'Preventivo + Corretivo']
export const PRIORIDADES = { P1: 'P1 – Alta', P2: 'P2 – Média', P3: 'P3 – Baixa' }
export const TIPOS_REGISTRO = ['E-mail', 'WhatsApp', 'Ligação', 'Nota'] // Nota não conta como contato

// Percentual de respostas e a cor: as mesmas faixas da tabela (views/Questionarios.vue, classeRespostas)
export const resultado = (q) => (q.enviados ? (q.respondidos / q.enviados) * 100 : null)
export const corDoResultado = (p) => (p === null ? 'cz' : p >= 70 ? 'ok' : p >= 40 ? 'at' : 'cr')

// Prazo que já passou em um processo que ainda não terminou (usado no painel e nas pendências)
export const prazoVencido = (q) => !!q.prazo && q.prazo < hojeIso() && q.status !== 'Concluído'

export const CATEGORIAS_PENDENCIA = [
  { id: 'p1', rotulo: 'Prioridade P1 – Alta', curto: 'P1', teste: (q) => q.prioridade === 'P1' },
  { id: 'inconsistencia', rotulo: 'Inconsistências identificadas', curto: 'Inconsistência', teste: (q) => q.validacao === 'Inconsistência identificada' },
  { id: 'reaplicacao', rotulo: 'Precisam de reaplicação', curto: 'Reaplicar', teste: (q) => q.reaplicacao === 'Reaplicação necessária' },
  { id: 'vencido', rotulo: 'Processos com prazo vencido', curto: 'Prazo vencido', teste: prazoVencido },
  // Só os em andamento: encerrado ou previsto sem a marca não pede ação
  { id: 'suporte', rotulo: 'Em andamento sem acompanhamento', curto: 'Sem suporte', teste: (q) => q.situacao === 'EM ANDAMENTO' && !q.acompanhado },
  { id: 'acao', rotulo: 'Próximas ações pendentes', curto: 'Ação pendente', teste: (q) => !!q.proximaAcao },
]
export const pendenciasDe = (q) => (q.status === 'Concluído' ? [] : CATEGORIAS_PENDENCIA.filter((c) => c.teste(q)))
