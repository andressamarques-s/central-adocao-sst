// Contas do painel de implantação. Cada linha é um treinamento previsto numa unidade; os gráficos só somam linhas.

export const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']

export const METRICAS = {
  previstos: { nome: 'Previstos', conta: () => true },
  realizados: { nome: 'Realizados', conta: (l) => l.situacao === 'realizado' },
  pendentes: { nome: 'Pendentes', conta: (l) => l.situacao !== 'realizado' },
  atrasados: { nome: 'Atrasados', conta: (l) => l.situacao === 'atrasado' },
  comdata: { nome: 'Com data marcada', conta: (l) => l.situacao !== 'realizado' && !!l.prevista },
  semdata: { nome: 'Sem data', conta: (l) => l.situacao !== 'realizado' && !l.prevista },
}

// Cada grupo devolve as chaves da linha: a unidade de uma dupla conta para as duas pessoas
export const GRUPOS = {
  uniao: { nome: 'União', chaves: (l) => [l.uniao] },
  associacao: { nome: 'Associação', chaves: (l) => [l.associacao] },
  instituicao: { nome: 'Empresa', chaves: (l) => [l.instituicao] },
  estado: { nome: 'Estado', chaves: (l) => [l.uf] },
  cidade: { nome: 'Cidade', chaves: (l) => [l.cidade] },
  treino: { nome: 'Treinamento', chaves: (l) => [l.treino] },
  resp: { nome: 'Responsável da unidade', chaves: (l) => l.responsaveis },
  quem: { nome: 'Quem realizou', chaves: (l) => [l.quem || 'Sem nome'] }, // no que falta, é quem vai realizar
  mes: { nome: 'Mês' },
  nenhum: { nome: 'Total', chaves: () => ['Total'] },
}

export function linhasDoPainel(dados) {
  const nomes = Object.fromEntries(dados.treinamentos.map((t) => [t.chave, t.nome]))
  const mes = (data) => (data && data.slice(0, 4) === String(dados.ano) ? Number(data.slice(5, 7)) - 1 : null)
  const semDono = dados.da_planilha ? 'Sem responsável' : 'Sem carteira'
  // Nome de unidade repetido (ex.: "Sede") ganha o nome da empresa, para o filtro não juntar duas
  const vezes = {}
  for (const u of dados.unidades) vezes[u.nome] = (vezes[u.nome] || 0) + 1
  return dados.unidades.flatMap((u, indice) => {
    const local = {
      unidade: indice, nome: u.nome, unidadeNome: vezes[u.nome] > 1 ? `${u.nome} — ${u.instituicao || 'Sem empresa'}` : u.nome,
      instituicao: u.instituicao || 'Sem empresa', uniao: u.uniao || 'Sem união', associacao: u.associacao || 'Sem associação',
      uf: u.uf || 'Sem estado', cidade: u.cidade || 'Sem cidade', responsaveis: u.responsaveis.length ? u.responsaveis : [semDono],
    }
    return u.itens.map((i) => ({
      ...local, treino: nomes[i.t], situacao: i.situacao, prevista: i.prevista, realizada: i.realizada, quem: i.quem,
      mesPrevisto: mes(i.prevista), mesFeito: mes(i.realizada),
    }))
  })
}

export const contar = (linhas, metrica) => linhas.filter(METRICAS[metrica].conta).length
export const porcento = (parte, todo) => (todo ? Math.round((parte / todo) * 100) : 0)

// Filtros próprios de um gráfico (união e período), além dos filtros da página
export function recorte(config, linhas) {
  let saida = config.uniao ? linhas.filter((l) => l.uniao === config.uniao) : linhas
  if (config.de > 0 || config.ate < 11) {
    saida = saida.filter((l) => {
      const mes = l.mesFeito ?? l.mesPrevisto
      return mes !== null && mes >= config.de && mes <= config.ate
    })
  }
  return saida
}

export function agrupar(linhas, grupo) {
  const mapa = new Map()
  for (const linha of linhas) {
    for (const chave of GRUPOS[grupo].chaves(linha)) {
      if (!mapa.has(chave)) mapa.set(chave, [])
      mapa.get(chave).push(linha)
    }
  }
  return mapa
}

// { categorias, series: [{ nome, metrica, valores }] } de um gráfico. `ultimoMes` = até onde já há realizado no ano
export function dadosDoGrafico(config, linhas, { treinos, ultimoMes }) {
  const doGrafico = recorte(config, linhas)
  // "Separar por treinamento": uma série para cada um, com o primeiro indicador marcado
  const series = config.dividir === 'treino' && config.grupo !== 'treino'
    ? treinos.filter((t) => doGrafico.some((l) => l.treino === t)).map((treino) => ({ metrica: config.metricas[0], nome: treino, treino }))
    : config.metricas.map((metrica) => ({ metrica, nome: METRICAS[metrica].nome }))
  const daSerie = (lista, s) => (s.treino ? lista.filter((l) => l.treino === s.treino) : lista)
  if (config.grupo === 'mes') {
    const meses = MESES.map((_, i) => i).filter((i) => i >= config.de && i <= config.ate)
    return {
      categorias: meses.map((i) => MESES[i]),
      series: series.map((s) => {
        const lista = daSerie(doGrafico, s).filter(METRICAS[s.metrica].conta)
        const campo = s.metrica === 'realizados' ? 'mesFeito' : 'mesPrevisto'
        return { ...s, valores: meses.map((i) => (s.metrica === 'realizados' && i > ultimoMes ? null : lista.filter((l) => l[campo] === i).length)) }
      }),
    }
  }
  const mapa = agrupar(doGrafico, config.grupo)
  const todas = config.grupo === 'treino'
    ? treinos.filter((t) => mapa.has(t))
    : [...mapa.keys()].sort((a, b) => contar(mapa.get(b), config.metricas[0]) - contar(mapa.get(a), config.metricas[0]))
  // Quem não tem nada nos indicadores escolhidos não vira barra
  const categorias = todas.filter((c) => config.metricas.some((m) => contar(mapa.get(c), m)))
  return { categorias, series: series.map((s) => ({ ...s, valores: categorias.map((c) => contar(daSerie(mapa.get(c), s), s.metrica)) })) }
}
