/**
 * 自定义指令统一注册入口。
 * 在 main.ts 中由 installDirectives(app) 全局注册，页面可直接使用 v-debounce。
 */

import type { App } from 'vue'
import { debounce } from './debounce'

export function installDirectives(app: App): void {
  app.directive('debounce', debounce)
}

export { debounce }
