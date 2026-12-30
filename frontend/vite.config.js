import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// Em desenvolvimento o Vite repassa /api e /admin para o Django (porta 8000), assim o
// cookie de sessão e o CSRF funcionam como em produção. No build, os arquivos vão para
// dist/ e o Django serve tudo em /static/.
// Se as portas padrão estiverem ocupadas: BACK_URL (Django) e VITE_PORT (este servidor)
const alvo = globalThis.process?.env?.BACK_URL || 'http://127.0.0.1:8000'
const porta = Number(globalThis.process?.env?.VITE_PORT) || 5173
export default defineConfig(({ command }) => ({
  plugins: [vue()],
  base: command === 'build' ? '/static/' : '/',
  server: {
    host: '0.0.0.0',
    port: porta,
    proxy: {
      '/api': alvo,
      '/admin': alvo,
      '/static/admin': alvo,
    },
  },
}))
