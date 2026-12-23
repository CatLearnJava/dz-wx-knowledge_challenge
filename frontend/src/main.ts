import { createSSRApp } from 'vue'
import App from './App.vue'
import { installDirectives } from './directives'

// uni-app Vue3 入口：由框架在应用启动时调用 createApp
export function createApp() {
  const app = createSSRApp(App)
  installDirectives(app)
  return { app }
}
