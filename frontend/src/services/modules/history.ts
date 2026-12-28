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
  /** 出题来源：web 联网搜索 / knowledge 知识库 / knowledge_web 知识库+联网 */
  source_type: string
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
  /** 出题来源与知识库文档信息，供“再来一组”复原出题方式 */
  source_type: string
  doc_id: string | null
  doc_file_name: string | null
  use_web_search: boolean
}

/** 出题来源中文标签，未知类型回退为联网搜索 */
export function getQuizSourceLabel(sourceType?: string | null): string {
  if (sourceType === 'knowledge') return '知识库'
  if (sourceType === 'knowledge_web') return '知识库+联网'
  return '联网搜索'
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
