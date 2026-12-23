/**
 * 认证模块：小程序微信登录 / 开发环境 mock 登录、登录态缓存与等待登录流程。
 *
 * 何时调用：
 * - App.vue onLaunch 调用 ensureLogin() 自动换取 token（小程序优先微信登录，失败可回退 mock）；
 * - 业务页在首个需要登录态的请求前调用 waitForLogin() 等待登录完成。
 */

import { clearToken, getToken, request, setToken } from '../api'

export interface UserBrief {
  id: number
  username: string | null
  nickname: string
  avatar_url: string
  total_xp: number
  /** 以下统计字段由 GET /users/me 返回；登录响应中可能不存在 */
  quiz_count?: number
  correct_count?: number
  average_accuracy?: number
}

interface UserLoginResponse {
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

/* ---- 自动登录（小程序微信登录优先 + 开发环境 mock 兜底） ---- */

let loginTask: Promise<boolean> | null = null
let loginReady = false
let lastLoginFailAt = 0
const LOGIN_RETRY_COOLDOWN_MS = 3000

/** 获取微信登录 code；仅小程序端可用 */
function requestWechatCode(): Promise<string> {
  // #ifdef MP-WEIXIN
  return new Promise<string>((resolve, reject) => {
    uni.login({
      provider: 'weixin',
      success: (res) => {
        if (res.code) {
          resolve(res.code)
          return
        }
        reject(new Error('微信登录未返回 code'))
      },
      fail: () => reject(new Error('微信登录调用失败')),
    })
  })
  // #endif
  // #ifndef MP-WEIXIN
  return Promise.reject(new Error('当前平台不支持微信登录'))
  // #endif
}

async function loginWithWechat(): Promise<boolean> {
  // #ifdef MP-WEIXIN
  try {
    const code = await requestWechatCode()
    const data = await request<UserLoginResponse>('/auth/wechat-login', {
      method: 'POST',
      data: { code },
    })
    setToken(data.access_token)
    setCachedUser(data.user)
    return true
  } catch (err) {
    console.warn('[login] 微信登录失败，尝试回退 mock 登录', err)
    return false
  }
  // #endif
  // #ifndef MP-WEIXIN
  return false
  // #endif
}

async function loginWithMock(): Promise<boolean> {
  if (!MOCK_LOGIN_ENABLED) return false
  try {
    const data = await request<UserLoginResponse>('/auth/mock-login', {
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
    console.warn('[login] 自动 mock 登录失败', err)
    return false
  }
}

/**
 * 何时调用：App.vue onLaunch 启动时自动调用一次；waitForLogin() 在登录失败后也会触发重试。
 * 返回是否登录成功：小程序端优先微信登录，失败且允许 mock 时回退 mock；H5 直接走 mock。
 * 全部失败时清理凭证按游客态继续；失败结果不会永久缓存，冷却后可再次尝试。
 */
export function ensureLogin(options: { force?: boolean } = {}): Promise<boolean> {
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
    const wechatOk = await loginWithWechat()
    if (wechatOk) {
      loginReady = true
      lastLoginFailAt = 0
      return true
    }
    const mockOk = await loginWithMock()
    if (mockOk) {
      loginReady = true
      lastLoginFailAt = 0
      return true
    }
    // 登录失败不阻断核心功能，清理残留凭证后按游客态继续
    loginReady = false
    lastLoginFailAt = Date.now()
    clearToken()
    clearCachedUser()
    return false
  }

  loginTask = run().finally(() => {
    loginTask = null
  })
  return loginTask
}

/**
 * 何时调用：需要带登录态的业务请求前调用（如生成题目、获取用户资料、生成报告前），
 * 等待/触发自动登录；若此前失败且已过冷却期会重新尝试，成功后页面可拿到真实 XP。
 */
export async function waitForLogin(): Promise<void> {
  if (getToken() && getCachedUser()) return
  if (!MOCK_LOGIN_ENABLED && !isWechatPlatform()) return
  await ensureLogin()
}

function isWechatPlatform(): boolean {
  // #ifdef MP-WEIXIN
  return true
  // #endif
  // #ifndef MP-WEIXIN
  return false
  // #endif
}
