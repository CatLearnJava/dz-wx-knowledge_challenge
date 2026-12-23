/**
 * 通用请求层：只负责 API 地址、请求/响应格式、token 注入与 uni.request 封装。
 * 业务相关类型与接口统一放在 services/modules/ 目录下。
 *
 * 何时调用：
 * - 各业务模块（services/modules/*.ts）通过 request<T>() 发起请求；
 * - 登录模块通过 token 存取函数维护登录态。
 */

import { computed, ref } from 'vue'

export interface ApiResponse<T> {
  code: number
  message: string
  data: T
}

export interface ErrorResponseBody {
  code: number
  message: string
  data: null
  trace_id?: string
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  data?: Record<string, unknown>
  timeout?: number
}

// 未配置环境变量时默认指向本地后端；真机/生产地址通过 VITE_API_BASE_URL 注入
const BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1'
).replace(/\/+$/, '')

const TOKEN_KEY = 'token'

/* ---- 通用 token 存取（响应式登录态，供页面区分游客/登录显示） ---- */

const tokenState = ref('')
let tokenLoaded = false

function loadTokenFromStorage(): string {
  if (!tokenLoaded) {
    tokenLoaded = true
    try {
      const stored = uni.getStorageSync(TOKEN_KEY)
      tokenState.value = typeof stored === 'string' ? stored : ''
    } catch {
      tokenState.value = ''
    }
  }
  return tokenState.value
}

export function getToken(): string {
  return loadTokenFromStorage()
}

export function setToken(token: string): void {
  tokenLoaded = true
  tokenState.value = token
  uni.setStorageSync(TOKEN_KEY, token)
}

export function clearToken(): void {
  tokenLoaded = true
  tokenState.value = ''
  uni.removeStorageSync(TOKEN_KEY)
}

/** 是否处于登录态（有 token）；游客态下不应展示经验值奖励 */
export const isLoggedIn = computed(() => Boolean(loadTokenFromStorage()))

/* ---- 通用请求封装 ---- */

/**
 * 何时调用：各业务模块的接口函数内部调用，页面不要直接使用。
 * 统一拼接 BASE_URL、注入 Bearer token、解析后端 {code,message,data} 响应。
 */
export function request<T>(url: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', data, timeout = 120000 } = options
  const header: Record<string, string> = {
    'Content-Type': 'application/json',
  }
  const token = getToken()
  if (token) {
    header.Authorization = `Bearer ${token}`
  }

  return new Promise<T>((resolve, reject) => {
    uni.request({
      url: `${BASE_URL}${url}`,
      method,
      data,
      header,
      timeout,
      success: (res) => {
        const statusCode = res.statusCode
        const body = res.data as ApiResponse<T> | ErrorResponseBody | string | undefined

        if (body && typeof body === 'object' && typeof body.code === 'number') {
          if (body.code === 4010) {
            clearToken()
            reject(new Error(body.message || '登录已过期，请重新进入小程序'))
            return
          }
          if (body.code !== 0) {
            reject(new Error(body.message || '请求失败'))
            return
          }
          resolve((body as ApiResponse<T>).data)
          return
        }

        if (statusCode >= 200 && statusCode < 300) {
          resolve(body as T)
          return
        }
        reject(new Error(`请求失败（HTTP ${statusCode}）`))
      },
      fail: (err) => {
        const errMsg = (err as { errMsg?: string }).errMsg || ''
        console.error('[request] 请求失败', `${BASE_URL}${url}`, errMsg)
        const message = errMsg.includes('timeout')
          ? '请求超时，请稍后重试'
          : `网络异常：${errMsg || '请检查后端服务是否已启动'}`
        reject(new Error(message))
      },
    })
  })
}
