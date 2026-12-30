import { createApp } from 'vue'
import App from './App.vue'
import router from './router.js'
import './estilo.css'
import './tema-escuro.css'
import './tema.js'

createApp(App).use(router).mount('#app')
