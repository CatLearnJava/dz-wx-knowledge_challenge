/**
 * 用户模块：当前用户资料查询与编辑接口（接口调用时机由 Pinia 用户 Store 统一编排）。
 *
 * 何时调用：
 * - Pinia 用户 Store 的 initialize/updateProfile/refreshUserInfo 内部调用；
 * - getMe() 对齐后端 GET /api/v1/users/me，updateMe() 对齐 PUT /api/v1/users/me。
 */

import { request, uploadFile } from '../api'
import type { UserBrief } from './auth'

export type UserInfo = UserBrief & {
  quiz_count: number
  correct_count: number
  average_accuracy: number
}

export const DEFAULT_USER: UserInfo = {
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

export interface UpdateProfilePayload {
  nickname?: string
  avatar_url?: string
}

/**
 * 何时调用：我的页保存昵称或选择头像后调用；仅更新传入字段。
 * 返回更新后的完整资料（含闯关统计），调用方负责同步本地缓存与 composable 状态。
 */
export function updateMe(payload: UpdateProfilePayload): Promise<UserInfo> {
  return request<UserInfo>('/users/me', {
    method: 'PUT',
    data: { ...payload },
  })
}

/**
 * 何时调用：我的页选择新头像后调用；multipart 字段名固定为 file。
 * 后端校验并上传 COS 后返回更新后的完整资料（avatar_url 为永久公网地址）。
 */
export function uploadAvatar(options: {
  filePath: string
  file?: File
}): Promise<UserInfo> {
  return uploadFile<UserInfo>('/users/me/avatar', {
    filePath: options.filePath,
    file: options.file,
    name: 'file',
    timeout: 60000,
  })
}
