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
  /** 以下统计字段由 GET /users/me 返回；mock 登录响应中可能不存在 */
  quiz_count?: number
  correct_count?: number
  average_accuracy?: number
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
let loginReady = false
let lastLoginFailAt = 0
const LOGIN_RETRY_COOLDOWN_MS = 3000

/**
 * 何时调用：App.vue onLaunch 启动时自动调用一次；waitForLogin() 在登录失败后也会触发重试。
 * 返回是否登录成功；失败或接口关闭时按游客态继续。
 * 注意：失败结果不会永久缓存，冷却后可再次尝试（避免启动时后端未就绪导致整个会话无法登录）。
 */
export function ensureMockLogin(options: { force?: boolean } = {}): Promise<boolean> {
  if (!MOCK_LOGIN_ENABLED) return Promise.resolve(false)

  if (!options.force) {
    if (loginReady && getToken()) return Promise.resolve(true)
    if (loginTask) return loginTask
    if (getToken() && getCachedUser()) {
      loginReady = true
      return Promise.resolve(true)
    }
    if (lastLoginFailAt && Date.now() - lastLoginFailAt < LOGIN_RETRY_COOLDOWN_MS) {
      return Promise.resolve(false)
    }
  }

  const run = async (): Promise<boolean> => {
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
      loginReady = true
      lastLoginFailAt = 0
      return true
    } catch (err) {
      // mock 登录失败不阻断核心功能，清理残留凭证后按游客态继续
      console.warn('[login] 自动 mock 登录失败', err)
      loginReady = false
      lastLoginFailAt = Date.now()
      clearToken()
      clearCachedUser()
      return false
    }
  }

  loginTask = run().finally(() => {
    loginTask = null
  })
  return loginTask
}

/**
 * 何时调用：需要带登录态的业务请求前调用（如生成题目、获取用户资料、生成报告前），
 * 等待/触发自动 mock 登录；若此前失败且已过冷却期会重新尝试，成功后页面可拿到真实 XP。
 */
export async function waitForLogin(): Promise<void> {
  if (!MOCK_LOGIN_ENABLED) return
  if (getToken() && getCachedUser()) return
  await ensureMockLogin()
}
