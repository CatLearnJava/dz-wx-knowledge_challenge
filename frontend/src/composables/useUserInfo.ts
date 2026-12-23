/**
 * 用户资料组合式函数：跨页面共享当前用户（昵称、头像、total_xp）。
 * 页面在 setup 中调用 useUserInfo()，onShow 时调用 refreshUserInfo() 同步最新值。
 */

import { ref } from 'vue'
import { getCachedUser, type UserBrief } from '../services/modules/auth'
import { DEFAULT_USER, refreshCurrentUser } from '../services/modules/user'

const userInfo = ref<UserBrief>({ ...DEFAULT_USER })

function syncFromCache() {
  const cached = getCachedUser()
  if (cached) {
    userInfo.value = cached
  }
}

export function useUserInfo() {
  syncFromCache()

  async function refreshUserInfo() {
    userInfo.value = await refreshCurrentUser()
  }

  return { userInfo, refreshUserInfo }
}
