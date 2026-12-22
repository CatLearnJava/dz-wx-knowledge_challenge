/// <reference types="vite/client" />

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<Record<string, unknown>, Record<string, unknown>, any>
  export default component
}

interface ImportMetaEnv {
  /** 后端 API 基地址（含 /api/v1），未配置时默认本地开发地址 */
  readonly VITE_API_BASE_URL?: string
  /** 设为 false 可关闭启动自动 mock 登录 */
  readonly VITE_MOCK_LOGIN_ENABLED?: string
  /** 本地开发 mock 账号，默认 student */
  readonly VITE_MOCK_USERNAME?: string
  /** 本地开发 mock 密码，默认 student123 */
  readonly VITE_MOCK_PASSWORD?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
