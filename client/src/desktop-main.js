import { createApp } from 'vue'
import './style.css'
const view = window.pivideoDesktop?.preview ? await import('./DesktopApp.vue') : await import('./App.vue')
createApp(view.default).mount('#app')
