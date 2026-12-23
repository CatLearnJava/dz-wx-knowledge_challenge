/**
 * 闯关历史模块：服务端历史列表/详情接口（登录态使用）。
 *
 * 何时调用：
 * - 首页/我的页登录态获取闯关记录时调用 getQuizHistory()；
 * - 报告页从服务端历史进入（本地无缓存）时调用 getQuizDetail()。
 */

import { request } from '../api'
import type { AnswerRecord, Question } from './quiz'
import type { ReportGenerateResponse } from './report'

export interface ServerHistoryItem {
  quiz_id: string
  title: string
  accuracy: number
  question_count: number
  created_at: string
}

export interface ServerHistoryList {
  items: ServerHistoryItem[]
  total: number
  page: number
  page_size: number
}

export interface ServerQuizDetail {
  quiz_id: string
  title: string
  summary: string
  user_input: string | null
  questions: Question[]
  answer_records: AnswerRecord[]
  report: ReportGenerateResponse
  created_at: string
}

export function getQuizHistory(
  page = 1,
  pageSize = 10,
): Promise<ServerHistoryList> {
  return request<ServerHistoryList>(
    `/users/quizzes?page=${page}&page_size=${pageSize}`,
  )
}

export function getQuizDetail(quizId: string): Promise<ServerQuizDetail> {
  return request<ServerQuizDetail>(`/users/quizzes/${encodeURIComponent(quizId)}`)
}
