/**
 * 报告模块：复盘报告相关类型定义与 /report 接口请求。
 *
 * 何时调用：
 * - 极简报告页拿到闯关页保存的题目与答题记录后调用 generateReport()。
 */

import { request } from '../api'
import type { AnswerRecord, Question } from './quiz'

export interface ReportGenerateRequest {
  quiz_id: string
  topic: string
  questions: Question[]
  answer_records: AnswerRecord[]
}

export interface ReportGenerateResponse {
  accuracy: number
  mastered_points: string[]
  weak_points: string[]
  three_line_summary: string[]
  advice: string[]
  share_quote: string
}

/**
 * 何时调用：极简报告页加载/点击“重新生成”时调用。
 * 对齐后端 POST /api/v1/report/generate；登录态由通用请求层自动带 Bearer token。
 */
export function generateReport(
  params: ReportGenerateRequest,
): Promise<ReportGenerateResponse> {
  return request<ReportGenerateResponse>('/report/generate', {
    method: 'POST',
    data: {
      quiz_id: params.quiz_id,
      topic: params.topic,
      questions: params.questions,
      answer_records: params.answer_records,
    },
    timeout: 600000,
  })
}
