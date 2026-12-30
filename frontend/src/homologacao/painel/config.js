// Como cada gráfico do painel começa. São só dados: o botão Editar muda e quem pode salva para todos.

const BASE = { de: 0, ate: 11, uniao: '', paleta: 'semaforo', empilhar: false, rotulos: true, dividir: '' }

export const TIPOS = { colunas: 'Colunas', barras: 'Barras deitadas', linhas: 'Linhas', rosca: 'Rosca', medidor: 'Medidor', mapa: 'Mapa', tabela: 'Tabela' }
export const LARGURAS = { 4: 'Um terço', 5: 'Menor que a metade', 6: 'Metade', 7: 'Maior que a metade', 8: 'Dois terços', 12: 'Linha inteira' }

export const PALETAS = {
  semaforo: { nome: 'Semáforo', previstos: '#8592a6', realizados: '#1f8a5b', pendentes: '#c2362b', atrasados: '#d98400', comdata: '#2a78d6', semdata: '#9aa5b4' },
  azul: { nome: 'Azul institucional', previstos: '#9db6cc', realizados: '#1f6fa8', pendentes: '#519ced', atrasados: '#0e3d7e', comdata: '#6aabf1', semdata: '#a9c3dc' },
  contraste: { nome: 'Alto contraste', previstos: '#8592a6', realizados: '#257de0', pendentes: '#f47230', atrasados: '#6a4ce2', comdata: '#00a383', semdata: '#d99200' },
}

const grafico = (titulo, tipo, grupo, metricas, col, extra = {}) => ({ ...BASE, titulo, tipo, grupo, metricas, col, ...extra })

export const GRAFICOS = {
  mapa: grafico('Treinamentos por estado', 'mapa', 'estado', ['realizados'], 7),
  uniao: grafico('Situação por união', 'barras', 'uniao', ['realizados', 'pendentes'], 5, { empilhar: true }),
  treino: grafico('Por treinamento', 'colunas', 'treino', ['previstos', 'realizados', 'pendentes'], 8, { rotulos: false }),
  geral: grafico('Percentual de realização', 'medidor', 'nenhum', ['realizados'], 4),
  mes: grafico('Evolução por mês', 'linhas', 'mes', ['previstos', 'realizados'], 12),
  carteiras: grafico('Carteiras por responsável', 'colunas', 'resp', ['previstos', 'pendentes', 'realizados'], 12),
  tecGeral: grafico('Percentual da carteira', 'medidor', 'nenhum', ['realizados'], 4),
  tecFeitos: grafico('Realizados por mês', 'colunas', 'mes', ['realizados'], 8),
  tecPrevistos: grafico('Previstos por mês', 'colunas', 'mes', ['previstos'], 12),
  porResponsavel: grafico('Quem realizou', 'colunas', 'quem', ['realizados'], 6),
  pendentesUniao: grafico('Pendentes por união', 'barras', 'uniao', ['pendentes'], 6),
}
