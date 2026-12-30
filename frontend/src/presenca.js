// Filtros da presença em treinamento (planilha do Suporte), iguais no Painel e nos Relatórios.
// Nada marcado em uma lista = todos. O período vem do mês escolhido ou, com "período personalizado", de De/Até.
import { computed, nextTick, reactive, ref } from 'vue'
import { api } from './api.js'

export function usarFiltrosPresenca() {
  const opcoes = ref({ unioes: [], campos: [], unidades: [], treinamentos: [], profissionais: [], meses: [], remetentes: [] })
  const filtro = reactive({ uniao: '', campos: [], unidades: [], treinamentos: [], profissionais: [], mes: '', personalizado: false, de: '', ate: '' })

  // Campos oferecidos: os da união escolhida, se houver
  const camposDisponiveis = computed(() => opcoes.value.campos
    .filter((c) => !filtro.uniao || String(c.uniao) === String(filtro.uniao))
    .map((c) => ({ valor: c.sigla, rotulo: c.nome ? `${c.sigla} - ${c.nome}` : c.sigla })))
  // Unidades oferecidas: as dos campos que ainda valem (escolhidos ou, sem escolha, os da união)
  const unidadesDisponiveis = computed(() => {
    const validos = new Set(filtro.campos.length ? filtro.campos : camposDisponiveis.value.map((c) => c.valor))
    return opcoes.value.unidades.filter((u) => validos.has(u.campo)).map((u) => ({ valor: u.nome, rotulo: u.nome }))
  })

  const periodo = computed(() => {
    if (filtro.personalizado) return { inicio: filtro.de, fim: filtro.ate }
    const mes = opcoes.value.meses.find((m) => m.valor === filtro.mes)
    return mes ? { inicio: mes.inicio, fim: mes.fim } : {}
  })

  // O que vai para a API (só o que foi escolhido)
  const paraApi = computed(() => ({
    uniao: filtro.uniao || undefined, campos: filtro.campos, unidades: filtro.unidades,
    treinamentos: filtro.treinamentos, profissionais: filtro.profissionais, ...periodo.value,
  }))

  // Tira do filtro o que a união ou os campos escolhidos deixaram de oferecer
  function limparExcedentes() {
    const campos = new Set(camposDisponiveis.value.map((c) => c.valor))
    const camposValidos = filtro.campos.filter((c) => campos.has(c))
    if (camposValidos.length !== filtro.campos.length) filtro.campos = camposValidos  // só mexe se mudou: evita nova consulta à toa
    const unidades = new Set(unidadesDisponiveis.value.map((u) => u.valor))
    const unidadesValidas = filtro.unidades.filter((u) => unidades.has(u))
    if (unidadesValidas.length !== filtro.unidades.length) filtro.unidades = unidadesValidas
  }

  // Escolheu uma união: já marca todos os campos dela (dá para desmarcar alguns). "Todas" limpa a escolha de campos.
  function aoEscolherUniao() {
    nextTick(() => {  // espera o v-model gravar a união
      filtro.campos = filtro.uniao
        ? opcoes.value.campos.filter((c) => String(c.uniao) === String(filtro.uniao)).map((c) => c.sigla)
        : []
    })
  }

  async function carregarOpcoes() {
    opcoes.value = await api.presencaOpcoes()   // o período começa em "Todos": o mês só é filtrado quando a pessoa escolhe
  }

  // Filtro salvo -> estado da tela
  function aplicar(salvo) {
    Object.assign(filtro, { uniao: '', campos: [], unidades: [], treinamentos: [], profissionais: [], mes: '', personalizado: false, de: '', ate: '' })
    for (const chave of ['uniao', 'campos', 'unidades', 'treinamentos', 'profissionais']) if (salvo[chave]) filtro[chave] = salvo[chave]
    if (salvo.inicio || salvo.fim) {
      const mes = opcoes.value.meses.find((m) => m.inicio === salvo.inicio && m.fim === salvo.fim)
      if (mes) filtro.mes = mes.valor
      else Object.assign(filtro, { personalizado: true, de: salvo.inicio || '', ate: salvo.fim || '' })
    }
  }

  return { opcoes, filtro, camposDisponiveis, unidadesDisponiveis, periodo, paraApi, limparExcedentes, carregarOpcoes, aoEscolherUniao, aplicar }
}

export const dataBr = (iso) => (iso ? iso.split('-').reverse().join('/') : '—')

// Cores das áreas e dos treinamentos nos gráficos: as mesmas do modelo do relatório em PDF (a cor vem do backend como posição)
export const PALETA_PRESENCA = ['#3b82d6', '#f0a12f', '#1fa89a', '#e0526c', '#8067c9', '#5b7083']
// Cores das ÁREAS (posição = número que vem do servidor): 0 AMX #0DE3FF, 1 GPX #009B59, 2 SUX #FF0000, 3 SST #00558C, 4 e 5 outras
export const PALETA_AREAS = ['#0DE3FF', '#009B59', '#FF0000', '#00558C', '#8067c9', '#5b7083']
const COR_DA_SIGLA = { AMX: 0, GPX: 1, SUX: 2, SST: 3 }
// A cor de uma área vem da sigla (não da posição); as outras áreas usam a cor que veio do servidor
export const corDaArea = (a) => {
  const s = String(a.sigla || '').trim().toUpperCase()
  return PALETA_AREAS[s in COR_DA_SIGLA ? COR_DA_SIGLA[s] : (a.cor >= 4 ? a.cor : 4)]
}
export const nPct = (n) => `${Number(n).toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%`
