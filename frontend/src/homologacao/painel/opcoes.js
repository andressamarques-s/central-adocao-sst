// Monta a opção do ECharts para cada tipo de gráfico do painel
import { registerMap, use } from 'echarts/core'
import { GaugeChart, LineChart, MapChart } from 'echarts/charts'
import { VisualMapComponent } from 'echarts/components'
import { corDaSerie, FONTE, tooltipBase } from '../../graficos.js'
import { agrupar, contar, dadosDoGrafico, METRICAS, porcento, recorte } from './calculo.js'
import { PALETAS } from './config.js'
import brasil from './brasil-uf.json'

use([GaugeChart, LineChart, MapChart, VisualMapComponent])
registerMap('brasil', brasil)

const numero = (v) => (v ?? 0).toLocaleString('pt-BR')
const nomeDe = (metrica) => METRICAS[metrica].nome
const VARIAS = ['#257de0', '#f47230', '#00a383', '#d99200', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647', '#5b6b82']

function medidor(config, linhas, c, cor) {
  const doGrafico = recorte(config, linhas)
  const valor = porcento(contar(doGrafico, config.metricas[0]), doGrafico.length)
  return {
    series: [{
      type: 'gauge', startAngle: 200, endAngle: -20, radius: '100%', center: ['50%', '62%'], min: 0, max: 100,
      progress: { show: true, width: 22, itemStyle: { color: cor(config.metricas[0]) } },
      axisLine: { lineStyle: { width: 22, color: [[1, c.grade]] } },
      pointer: { show: false }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false },
      detail: { formatter: '{value}%', fontSize: 40, fontWeight: 800, color: c.texto, offsetCenter: [0, 0] },
      title: { color: c.fraco, fontSize: 13, offsetCenter: [0, '34%'] },
      data: [{ value: valor, name: `${nomeDe(config.metricas[0])} sobre previstos` }],
    }],
  }
}

function mapa(config, linhas, c, cor, selecionado) {
  const metrica = config.metricas[0]
  const dados = [...agrupar(recorte(config, linhas), 'estado')].map(([uf, doEstado]) => ({
    name: uf, value: contar(doEstado, metrica), previstos: doEstado.length, realizados: contar(doEstado, 'realizados'),
    pendentes: contar(doEstado, 'pendentes'), selected: uf === selecionado,
  }))
  const maximo = Math.max(1, ...dados.map((d) => d.value))
  return {
    tooltip: {
      ...tooltipBase(c),
      formatter: (p) => (p.data
        ? `<b>${p.name}</b><br>Previstos: ${numero(p.data.previstos)}<br>Realizados: ${numero(p.data.realizados)} (${porcento(p.data.realizados, p.data.previstos)}%)<br>Pendentes: ${numero(p.data.pendentes)}`
        : `<b>${p.name}</b><br>Nada previsto`),
    },
    visualMap: {
      min: 0, max: maximo, left: 0, bottom: 0, text: [`${nomeDe(metrica)}: ${numero(maximo)}`, '0'], calculable: true,
      textStyle: { color: c.fraco, fontSize: 11 }, inRange: { color: ['#e4eef8', cor(metrica)] },
    },
    series: [{
      type: 'map', map: 'brasil', aspectScale: 1, layoutCenter: ['56%', '50%'], layoutSize: '94%', selectedMode: 'single',
      itemStyle: { areaColor: c.grade, borderColor: c.superficie, borderWidth: 1 },
      emphasis: { itemStyle: { areaColor: '#f2c14e' }, label: { color: '#16212e' } },
      select: { itemStyle: { areaColor: '#f2c14e' }, label: { color: '#16212e' } },
      label: { show: config.rotulos, fontSize: 10, color: '#16212e', textBorderColor: '#fff', textBorderWidth: 2 },
      data: dados,
    }],
  }
}

function rosca(config, dados, c, cor) {
  const porGrupo = config.grupo !== 'nenhum'
  return {
    color: VARIAS,
    tooltip: { ...tooltipBase(c), trigger: 'item' },
    legend: { bottom: 0, type: 'scroll', textStyle: { color: c.texto2 } },
    series: [{
      type: 'pie', radius: ['52%', '76%'], center: ['50%', '44%'],
      itemStyle: { borderColor: c.superficie, borderWidth: 2 }, label: { show: config.rotulos, color: c.texto2 },
      data: porGrupo
        ? dados.categorias.map((nome, i) => ({ name: nome, value: dados.series[0].valores[i] }))
        : dados.series.map((s) => ({ name: s.nome, value: s.valores.reduce((a, b) => a + (b || 0), 0), itemStyle: s.treino ? undefined : { color: cor(s.metrica) } })),
    }],
  }
}

function eixos(config, dados, c, cor, marcado) {
  const deitado = config.tipo === 'barras'
  const linha = config.tipo === 'linhas'
  const ordem = (lista) => (deitado ? [...lista].reverse() : lista)
  // Empilhado: pedaço menor que isso não comporta o número dentro (ele aparece ao passar o mouse)
  const separado = dados.series.some((s) => s.treino)
  const minimo = config.empilhar ? 0.07 * Math.max(0, ...dados.categorias.map((_, i) => dados.series.reduce((soma, s) => soma + (s.valores[i] || 0), 0))) : 0
  const categoria = {
    type: 'category', data: ordem(dados.categorias), axisTick: { show: false }, axisLine: { lineStyle: { color: c.eixo } },
    // Muitos nomes lado a lado: inclina para não se sobreporem
    axisLabel: { color: c.fraco, fontSize: 11, interval: 0, width: deitado ? 130 : 110, overflow: 'break', lineHeight: 13, rotate: !deitado && config.grupo !== 'mes' && dados.categorias.length > 7 ? 25 : 0 },
  }
  const valor = { type: 'value', minInterval: 1, axisLabel: { color: c.fraco, fontSize: 11, formatter: numero }, splitLine: { lineStyle: { color: c.grade } } }
  return {
    tooltip: { ...tooltipBase(c), trigger: 'axis', axisPointer: { type: linha ? 'line' : 'shadow' }, valueFormatter: (v) => (v == null ? '—' : numero(v)) },
    legend: {
      show: dados.series.length > 1, top: 0, right: 0, ...(dados.series.length > 3 ? { type: 'scroll', left: 0 } : {}),
      icon: 'roundRect', itemWidth: 12, itemHeight: 12, textStyle: { color: c.texto2, fontSize: 12 },
    },
    grid: { left: 8, right: 36, top: 34, bottom: 4, containLabel: true },
    xAxis: deitado ? valor : categoria,
    yAxis: deitado ? categoria : valor,
    series: dados.series.map((s, i) => ({
      name: s.nome, type: linha ? 'line' : 'bar', cursor: 'pointer',
      // com um mês escolhido, os outros ficam apagados
      data: ordem(s.valores.map((v, j) => (marcado && dados.categorias.includes(marcado) ? { value: v, itemStyle: { opacity: dados.categorias[j] === marcado ? 1 : 0.35 } } : v))), color: separado ? VARIAS[i % VARIAS.length] : cor(s.metrica),
      stack: config.empilhar ? 'total' : undefined, barMaxWidth: 22, smooth: true, symbolSize: 8, lineStyle: { width: 3 },
      itemStyle: { borderRadius: config.empilhar ? 0 : deitado ? [0, 5, 5, 0] : [5, 5, 0, 0], borderColor: c.superficie, borderWidth: config.empilhar ? 1 : 0 },
      label: {
        show: config.rotulos, position: config.empilhar ? 'inside' : deitado ? 'right' : 'top', fontSize: 11,
        color: config.empilhar ? '#fff' : c.texto2, formatter: (p) => (p.value && p.value >= minimo ? numero(p.value) : ''),
      },
      labelLayout: { hideOverlap: true },
    })),
  }
}

export function opcaoDoGrafico(config, linhas, contexto, c, selecionado) {
  const paleta = PALETAS[config.paleta] || PALETAS.semaforo
  const cor = (metrica) => corDaSerie(paleta[metrica])
  const opcao = config.tipo === 'medidor' ? medidor(config, linhas, c, cor)
    : config.tipo === 'mapa' ? mapa(config, linhas, c, cor, selecionado)
      : config.tipo === 'rosca' ? rosca(config, dadosDoGrafico(config, linhas, contexto), c, cor)
        : eixos(config, dadosDoGrafico(config, linhas, contexto), c, cor, selecionado)
  return { aria: { enabled: true }, textStyle: { fontFamily: FONTE }, ...opcao }
}
