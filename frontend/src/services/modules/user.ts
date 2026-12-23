/**
 * 用户模块：当前用户资料查询与本地缓存刷新。
 *
 * 何时调用：
 * - 首页 / 闯关页 / 我的页 onShow 时调用 refreshCurrentUser() 获取最新昵称与 total_xp；
 * - getUserInfo() 对齐后端 GET /api/v1/users/me。
 */

import { request } from '../api'
import {
  getCachedUser,
  setCachedUser,
  waitForLogin,
  type UserBrief,
} from './auth'

export type UserInfo = UserBrief & {
  quiz_count: number
  correct_count: number
  average_accuracy: number
}

export const DEFAULT_USER: UserBrief = {
  id: 0,
  username: null,
  nickname: '学习者',
  avatar_url: '',
  total_xp: 0,
  quiz_count: 0,
  correct_count: 0,
  average_accuracy: 0,
}

export function getMe(): Promise<UserInfo> {
  return request<UserInfo>('/users/me')
}

/**
 * 何时调用：页面 onShow 需要刷新用户资料/经验值，或报告生成成功后同步最新 XP。
 * 登录失败（游客态）或网络异常时回退到本地缓存，不阻断页面渲染。
 */
export async function refreshCurrentUser(): Promise<UserBrief> {
  const cached = getCachedUser()
  try {
    await waitForLogin()
    const fresh = await getMe()
    setCachedUser(fresh)
    return fresh
  } catch {
    return cached ?? { ...DEFAULT_USER }
  }
}
