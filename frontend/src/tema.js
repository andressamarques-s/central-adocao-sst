// Tema claro/escuro do site. A escolha fica no navegador, na mesma chave que o admin do Django usa (`theme`:
// auto, light ou dark), então vale para o site e para a Administração. "auto" segue o modo do computador.
// O index.html repete a regra antes de a tela aparecer, para não piscar claro no modo escuro.
import { reactive } from 'vue'

const CHAVE = 'theme'
const OPCOES = ['auto', 'light', 'dark']
export const ROTULO_TEMA = { auto: 'Automático', light: 'Claro', dark: 'Escuro' }

const sistemaEscuro = window.matchMedia('(prefers-color-scheme: dark)')

function ler() {
  try {
    const salvo = localStorage.getItem(CHAVE)
    return OPCOES.includes(salvo) ? salvo : 'auto'
  } catch {
    return 'auto'  // navegador sem armazenamento: segue o computador
  }
}

export const tema = reactive({ escolha: ler(), escuro: false })

function aplicar() {
  tema.escuro = tema.escolha === 'dark' || (tema.escolha === 'auto' && sistemaEscuro.matches)
  document.documentElement.dataset.modo = tema.escuro ? 'escuro' : 'claro'
}

export function trocarTema() {
  tema.escolha = OPCOES[(OPCOES.indexOf(tema.escolha) + 1) % OPCOES.length]
  try { localStorage.setItem(CHAVE, tema.escolha) } catch { /* sem armazenamento */ }
  aplicar()
}

sistemaEscuro.addEventListener('change', aplicar)
// Escolha trocada em outra aba (por exemplo, na Administração)
window.addEventListener('storage', (e) => { if (e.key === CHAVE) { tema.escolha = ler(); aplicar() } })
aplicar()
