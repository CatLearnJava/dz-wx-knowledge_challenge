/**
 * 用户 Store：Pinia 统一管理登录用户资料与刷新时机。
 *
 * 何时调用：
 * - App onLaunch 调用 initialize()：恢复本地缓存 → 自动登录 → GET /users/me 刷新并写入 Store；
 * - 我的页编辑昵称/头像调用 updateProfile()：PUT 更新后写回 Store，并再查一次 /users/me；
 * - 报告结算 XP 后调用 refreshUserInfo() 刷新经验值与统计。
 * 页面 onShow 不再主动刷新用户信息，避免每次切页重复请求 /users/me。
 */

import { ref } from 'vue'
import { defineStore } from 'pinia'
import { isLoggedIn } from '../services/api'
import {
  ensureLogin,
  getCachedUser,
  setCachedUser,
  waitForLogin,
  type UserBrief,
} from '../services/modules/auth'
import {
  DEFAULT_USER,
  getMe,
  updateMe,
  uploadAvatar as uploadAvatarRequest,
  type UpdateProfilePayload,
  type UserInfo,
} from '../services/modules/user'

function normalizeUser(user?: UserBrief | UserInfo | null): UserInfo {
  return {
    id: user?.id ?? DEFAULT_USER.id,
    username: user?.username ?? DEFAULT_USER.username,
    nickname: user?.nickname || DEFAULT_USER.nickname,
    avatar_url: user?.avatar_url ?? DEFAULT_USER.avatar_url,
    total_xp: user?.total_xp ?? DEFAULT_USER.total_xp,
    quiz_count: user?.quiz_count ?? 0,
    correct_count: user?.correct_count ?? 0,
    average_accuracy: user?.average_accuracy ?? 0,
  }
}

export const useUserStore = defineStore('user', () => {
  const userInfo = ref<UserInfo>(normalizeUser(getCachedUser()))
  const initialized = ref(false)
  const lastFetchedAt = ref(0)

  let initTask: Promise<void> | null = null
  let fetchTask: Promise<void> | null = null

  function setUser(user: UserBrief | UserInfo): void {
    const merged = normalizeUser(user)
    userInfo.value = merged
    setCachedUser(merged)
  }

  function resetGuest(): void {
    userInfo.value = { ...DEFAULT_USER }
    lastFetchedAt.value = 0
  }

  /** 调用 GET /users/me 并写入 Store；并发调用共享同一个请求。 */
  async function fetchUserInfo(): Promise<void> {
    if (!isLoggedIn.value) return
    if (fetchTask) return fetchTask
    fetchTask = (async () => {
      try {
        const fresh = await getMe()
        setUser(fresh)
        lastFetchedAt.value = Date.now()
      } finally {
        fetchTask = null
      }
    })()
    return fetchTask
  }

  /** 应用启动初始化：先用本地缓存渲染，登录成功后拉取一次用户资料。 */
  async function initialize(): Promise<void> {
    if (initialized.value) return
    if (initTask) return initTask
    initTask = (async () => {
      const cachedUser = getCachedUser()
      if (cachedUser) setUser(cachedUser)
      try {
        const loggedIn = await ensureLogin()
        if (loggedIn) {
          await fetchUserInfo()
        } else {
          resetGuest()
        }
      } catch (err) {
        console.warn('[user-store] 初始化用户信息失败', err)
        if (!isLoggedIn.value) resetGuest()
      } finally {
        initialized.value = true
      }
    })().finally(() => {
      initTask = null
    })
    return initTask
  }

  /** 需要拿最新用户资料时调用（如报告结算 XP 后）；等待登录完成再刷新。 */
  async function refreshUserInfo(): Promise<void> {
    await waitForLogin()
    if (!isLoggedIn.value) {
      resetGuest()
      return
    }
    try {
      await fetchUserInfo()
    } catch (err) {
      console.warn('[user-store] 刷新用户信息失败', err)
    }
  }

  /** 编辑资料：先写入 PUT 返回结果，再查询一次 /users/me 保证与后端一致。 */
  async function updateProfile(payload: UpdateProfilePayload): Promise<UserInfo> {
    const updated = await updateMe(payload)
    setUser(updated)
    try {
      await fetchUserInfo()
    } catch (err) {
      console.warn('[user-store] 编辑后刷新用户信息失败', err)
    }
    return userInfo.value
  }

  /** 上传头像到后端 COS：成功后写入返回的最新资料并刷新一次 /users/me。 */
  async function uploadAvatar(options: {
    filePath: string
    file?: File
  }): Promise<UserInfo> {
    const updated = await uploadAvatarRequest(options)
    setUser(updated)
    try {
      await fetchUserInfo()
    } catch (err) {
      console.warn('[user-store] 上传头像后刷新用户信息失败', err)
    }
    return userInfo.value
  }

  return {
    userInfo,
    initialized,
    lastFetchedAt,
    setUser,
    initialize,
    fetchUserInfo,
    refreshUserInfo,
    updateProfile,
    uploadAvatar,
  }
})
