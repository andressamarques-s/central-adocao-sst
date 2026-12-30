// Situação de adoção: rótulo, ícone e token de cor (a cor nunca aparece sozinha).
export const SITUACOES = {
  ATIVO: { rotulo: 'Ativo', icone: '●', cor: '--st-ativo', ordem: 0 },
  ATENCAO: { rotulo: 'Atenção', icone: '▲', cor: '--st-atencao', ordem: 1 },
  OCIOSO: { rotulo: 'Inativo', icone: '■', cor: '--st-ocioso', ordem: 2 },
  'SEM MOVIMENTO': { rotulo: 'Sem registro', icone: '○', cor: '--st-sem', ordem: 3 },
  PENDENTE: { rotulo: 'A mapear', icone: '…', cor: '--st-pendente', ordem: 4 },
  'SO EMPRESA': { rotulo: 'Só por empresa', icone: '—', cor: '--st-pendente', ordem: 5 },
  'NAO SE APLICA': { rotulo: 'Não se aplica', icone: '–', cor: '--st-pendente', ordem: 6 },
}

export function token(nome) {
  return getComputedStyle(document.documentElement).getPropertyValue(nome).trim()
}
