// O sino e a faixa de manutenção leem daqui: uma consulta só
import { reactive } from 'vue'
import { api } from './api.js'

export const INTERVALO = 5 * 60 * 1000
const vazio = () => ({ itens: [], naoLidos: 0, podeEnviar: false, manutencao: [], lidoEm: 0 })
export const avisos = reactive(vazio())

// Ao entrar outra pessoa no mesmo navegador, nada da anterior pode sobrar na tela
export const esquecerAvisos = () => Object.assign(avisos, vazio())

export async function lerAvisos() {
  avisos.lidoEm = Date.now()
  try {
    const r = await api.notificacoes()
    Object.assign(avisos, { itens: r.itens, naoLidos: r.nao_lidos, podeEnviar: r.pode_enviar, manutencao: r.manutencao })
  } catch {
    /* o aviso é complementar: se a leitura falhar, a tela segue sem ele */
  }
}

export const quando = (iso) => (iso ? new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '')
