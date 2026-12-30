// Período dos filtros, guardado na URL (?inicio=&fim=) para o link poder ser compartilhado.

export function hojeIso() {
  const d = new Date()
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
}

function menosMeses(iso, meses) {
  const d = new Date(iso + 'T12:00:00')
  d.setMonth(d.getMonth() - meses)
  return d.toISOString().slice(0, 10)
}

export const PRESETS = [
  { id: '12m', rotulo: 'Últimos 12 meses', calcular: (h) => ({ inicio: menosMeses(h, 12), fim: h }) },
  { id: '6m', rotulo: 'Últimos 6 meses', calcular: (h) => ({ inicio: menosMeses(h, 6), fim: h }) },
  { id: '3m', rotulo: 'Últimos 3 meses', calcular: (h) => ({ inicio: menosMeses(h, 3), fim: h }) },
  { id: 'ano', rotulo: 'Este ano', calcular: (h) => ({ inicio: h.slice(0, 4) + '-01-01', fim: h }) },
]

// Para o que vence (Convocação): o mês atual e os seguintes, sempre do dia 1 ao último dia do mês
function fimDoMesDaqui(iso, meses) {
  const [a, m] = iso.split('-').map(Number)
  return new Date(Date.UTC(a, m + meses, 0)).toISOString().slice(0, 10)
}
const inicioDoMes = (iso, meses = 0) => {
  const [a, m] = iso.split('-').map(Number)
  return new Date(Date.UTC(a, m - 1 + meses, 1)).toISOString().slice(0, 10)
}
export const PRESETS_VENCIMENTO = [
  { id: 'mes', rotulo: 'Este mês', calcular: (h) => ({ inicio: inicioDoMes(h), fim: fimDoMesDaqui(h, 0) }) },
  { id: 'proximo', rotulo: 'Próximo mês', calcular: (h) => ({ inicio: inicioDoMes(h, 1), fim: fimDoMesDaqui(h, 1) }) },
  { id: '3m', rotulo: 'Este mês e os 2 seguintes', calcular: (h) => ({ inicio: inicioDoMes(h), fim: fimDoMesDaqui(h, 2) }) },
  { id: '6m', rotulo: 'Este mês e os 5 seguintes', calcular: (h) => ({ inicio: inicioDoMes(h), fim: fimDoMesDaqui(h, 5) }) },
]

export function periodoDaRota(query) {
  return query.inicio && query.fim ? { inicio: query.inicio, fim: query.fim } : PRESETS[0].calcular(hojeIso())
}

export function dataBr(iso) {
  if (!iso) return '—'
  const [a, m, d] = iso.split('-')
  return `${d}/${m}/${a}`
}

const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']
export function mesCurto(aaaaMm) {
  const [a, m] = aaaaMm.split('-')
  return `${MESES[Number(m) - 1]}/${a.slice(2)}`
}
