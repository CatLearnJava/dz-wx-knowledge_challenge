/**
 * 认证模块：本地开发 mock 登录、登录态缓存与等待登录流程。
 *
 * 何时调用：
 * - App.vue onLaunch 调用 ensureMockLogin() 自动换取 token；
 * - 业务页在首个需要登录态的请求前调用 waitForLogin() 等待登录完成。
 */

import { clearToken, getToken, request, setToken } from '../api'

export interface UserBrief {
  id: number
  username: string | null
  nickname: string
  avatar_url: string
  total_xp: number
}

interface UserMockLoginResponse {
  access_token: string
  token_type: string
  expires_in: number
  user: UserBrief
}

const USER_KEY = 'userInfo'

// 本地开发预置学员账号；后端在非开发环境会关闭 mock 登录接口
const MOCK_LOGIN_ENABLED = import.meta.env.VITE_MOCK_LOGIN_ENABLED !== 'false'
const MOCK_LOGIN_USERNAME = import.meta.env.VITE_MOCK_USERNAME || 'student'
const MOCK_LOGIN_PASSWORD = import.meta.env.VITE_MOCK_PASSWORD || 'student123'

/* ---- 登录用户缓存 ---- */

export function getCachedUser(): UserBrief | null {
  const raw = uni.getStorageSync(USER_KEY)
  return raw && typeof raw === 'object' ? (raw as UserBrief) : null
}

export function setCachedUser(user: UserBrief): void {
  uni.setStorageSync(USER_KEY, user)
}

export function clearCachedUser(): void {
  uni.removeStorageSync(USER_KEY)
}

/* ---- 自动 mock 登录 ---- */

let loginTask: Promise<boolean> | null = null

/**
 * 何时调用：仅由 App.vue onLaunch 触发一次（页面不直接调用）。
 * 返回是否登录成功；失败或接口关闭时按游客态继续。
 */
export function ensureMockLogin(): Promise<boolean> {
  if (loginTask) return loginTask

  loginTask = (async () => {
    if (!MOCK_LOGIN_ENABLED) return false
    if (getToken() && getCachedUser()) return true

    try {
      const data = await request<UserMockLoginResponse>('/auth/mock-login', {
        method: 'POST',
        data: {
          username: MOCK_LOGIN_USERNAME,
          password: MOCK_LOGIN_PASSWORD,
        },
      })
      setToken(data.access_token)
      setCachedUser(data.user)
      return true
    } catch (err) {
      // mock 登录失败不阻断核心功能，清理残留凭证后按游客态继续
      console.warn('[login] 自动 mock 登录失败', err)
      clearToken()
      clearCachedUser()
      return false
    }
  })()

  return loginTask
}

/**
 * 何时调用：需要带登录态的业务请求前调用（如入口页生成题目前），
 * 等待启动时的自动 mock 登录流程结束；未触发登录时立即返回。
 */
export function waitForLogin(): Promise<void> {
  return loginTask ? loginTask.then(() => undefined) : Promise.resolve()
}
