// Registro só das peças do ECharts que usamos (deixa o pacote menor) e tema lido dos tokens CSS.
import { use } from 'echarts/core'
import { BarChart, PieChart } from 'echarts/charts'
import { AriaComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { SVGRenderer } from 'echarts/renderers'
import { token } from './situacao.js'
import { tema } from './tema.js'

use([BarChart, PieChart, GridComponent, TooltipComponent, LegendComponent, AriaComponent, SVGRenderer])

// Cores de série escritas nas telas que somem no fundo escuro, e o par delas
const NO_ESCURO = { '#00558c': '#4aa3df', '#b9cadb': '#4b6178', '#b9c6d3': '#5b6f83' }
export const corDaSerie = (cor) => (tema.escuro && cor ? NO_ESCURO[cor.toLowerCase()] || cor : cor)

export function cores() {
  void tema.escuro  // quem chama dentro de um computed redesenha o gráfico quando o tema muda
  return {
    texto: token('--texto'), texto2: token('--texto-2'), fraco: token('--texto-fraco'),
    grade: token('--grade'), eixo: token('--eixo'), superficie: token('--superficie'), serie1: token('--serie-1'),
  }
}

export function tooltipBase(c) {
  return {
    backgroundColor: c.superficie, borderColor: c.eixo, borderWidth: 1,
    textStyle: { color: c.texto, fontSize: 12 }, extraCssText: 'box-shadow: 0 2px 8px rgba(0,0,0,.12); border-radius: 8px;',
  }
}

export const FONTE = '"Plus Jakarta Sans", system-ui, -apple-system, "Segoe UI", sans-serif'
