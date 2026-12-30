// "Minha carteira": filtro ligado no menu. O servidor lê o cookie e devolve só as empresas e unidades da carteira
// (core/carteira.py). Trocar recarrega a página, para todas as telas e listas virem de novo.
import { sessao } from './sessao.js'

const lerCookie = () => document.cookie.split('; ').includes('carteira=1')

export const carteiraLigada = () => !!sessao.carteiras?.length && lerCookie()

export function ligarCarteira(ligar, rota) {
  document.cookie = `carteira=${ligar ? 1 : 0}; path=/; max-age=31536000; SameSite=Lax`
  // A empresa escolhida na tela pode não estar na carteira: volta para a visão geral, mantendo período e mês
  const caminho = rota.path.startsWith('/empresa') ? '/empresa' : rota.path
  const busca = new URLSearchParams(Object.entries(rota.query).filter(([nome]) => !['empresa', 'unidade', 'uniao'].includes(nome)))
  window.location.assign(caminho + (busca.size ? '?' + busca : ''))
}
