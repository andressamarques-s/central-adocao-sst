// Contas do filtro das tabelas (components/FiltroTabela.vue e components/CaixaFiltroColuna.vue)
//
// O pedido de filtro de uma coluna (estado.valores[rotulo]) tem um destes formatos:
//   'texto'                  contém o texto (digitado)
//   { igual: 'Valor' }       exatamente este valor
//   { lista: ['A', 'B'] }    qualquer um destes valores
//   { de, ate }              faixa: datas (AAAA-MM-DD) na coluna tipo 'data', números na coluna tipo 'num'
//   (a coluna 'num' também aceita faixa junto com igual/lista)

// Busca sem diferenciar acento nem maiúscula
export const normalizar = (texto) =>
  String(texto ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/\s+/g, ' ').trim()

// Textos de uma coluna na linha (uma coluna pode ter vários, ex.: empresas de um login)
export const valoresDe = (linha, coluna) =>
  [].concat(coluna.valor(linha) ?? []).filter((v) => v !== '' && v !== null && v !== undefined).map(String)

// Tudo o que a busca enxerga na linha; datas também no formato que aparece na tela
export function textoDaLinha(linha, colunas) {
  const partes = colunas.filter((c) => !c.semBusca).flatMap((c) => {
    const valores = valoresDe(linha, c)
    return c.tipo === 'data' ? valores.map((v) => v.slice(0, 10).split('-').reverse().join('/')) : valores
  })
  return normalizar(partes.join(' · '))
}

// O pedido tem algo marcado? (texto vazio e objeto sem nada contam como "sem filtro")
export const preenchido = (pedido) =>
  typeof pedido === 'object' && pedido
    ? !!(pedido.igual || pedido.lista?.length || pedido.de || pedido.ate)
    : !!pedido

// A linha atende ao pedido de filtro desta coluna?
export function passaColuna(linha, coluna, pedido) {
  if (coluna.tipo === 'data') {
    const data = String(coluna.valor(linha) || '').slice(0, 10)
    return !!data && (!pedido.de || data >= pedido.de) && (!pedido.ate || data <= pedido.ate)
  }
  const valores = valoresDe(linha, coluna)
  if (typeof pedido === 'string') {
    const termo = normalizar(pedido)
    return valores.some((v) => normalizar(v).includes(termo))
  }
  if (pedido.igual && !valores.includes(pedido.igual)) return false
  if (pedido.lista?.length && !valores.some((v) => pedido.lista.includes(v))) return false
  if (pedido.de || pedido.ate) {
    const n = Number(valores[0])
    if (!valores.length || Number.isNaN(n)) return false
    if (pedido.de && n < Number(pedido.de)) return false
    if (pedido.ate && n > Number(pedido.ate)) return false
  }
  return true
}

// Valores diferentes da coluna, na ordem em que aparecem na lista do filtro
export function opcoesDe(linhas, coluna) {
  const unicos = [...new Set(linhas.flatMap((l) => valoresDe(l, coluna)))]
  if (coluna.ordem) return unicos.sort((a, b) => coluna.ordem.indexOf(a) - coluna.ordem.indexOf(b))
  if (coluna.tipo === 'num') return unicos.sort((a, b) => Number(a) - Number(b))
  return unicos.sort((a, b) => a.localeCompare(b, 'pt-BR', { numeric: true }))
}

// Ordena pela coluna (dir 1 = crescente, -1 = decrescente). Linha sem valor fica sempre no fim.
export function ordenarLinhas(linhas, coluna, dir) {
  const chave = (l) => valoresDe(l, coluna)[0]
  const comparar = (x, y) => {
    if (coluna.ordem) return coluna.ordem.indexOf(x) - coluna.ordem.indexOf(y)
    if (coluna.tipo === 'num') return (Number(x) || 0) - (Number(y) || 0)
    return x.localeCompare(y, 'pt-BR', { numeric: true })
  }
  return [...linhas].sort((a, b) => {
    const x = chave(a)
    const y = chave(b)
    if (x === undefined || y === undefined) return (x === undefined) - (y === undefined)
    return comparar(x, y) * dir
  })
}
