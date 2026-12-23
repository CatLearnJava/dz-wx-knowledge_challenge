/**
 * 本地闯关历史：T09 阶段用本地缓存承载首页“最近闯关”与“我的”页统计/记录；
 * 同时按 quiz_id 缓存已生成的复盘报告，记录卡片点击即可回看（不重复调用 LLM）。
 *
 * 何时调用：
 * - 闯关页最后一题确认答案后调用 saveHistoryEntry() 写入记录；
 * - 报告页生成成功后调用 saveHistoryEntry() 回填 report；
 * - 首页 / 我的页读取 getHistoryList()；历史回看读取 getHistoryByQuizId()。
 */

import type {
  AnswerRecord,
  Difficulty,
  QuizGenerateResponse,
} from '../services/modules/quiz'
import type { ReportGenerateResponse } from '../services/modules/report'

export const HISTORY_STORAGE_KEY = 'localQuizHistory'
export const MAX_HISTORY_LENGTH = 20

export interface QuizGenerationSettings {
  userInput: string
  questionCount: number
  difficulty: Difficulty
}

export interface LocalHistoryItem {
  quizId: string
  title: string
  /** 报告接口的 topic 字段（沿用现有行为取闯关标题） */
  topic: string
  questionCount: number
  correctCount: number
  /** 0-100 整数 */
  accuracy: number
  completedAt: number
  quizData: QuizGenerateResponse
  answerRecords: AnswerRecord[]
  report?: ReportGenerateResponse
  /** 本次报告是否在登录态生成并结算了 XP（游客态为 false，不展示加经验） */
  xpRewarded?: boolean
  /** 本次出题参数，供报告页“再来一组”同主题重新生成使用 */
  settings?: QuizGenerationSettings
}

export interface SaveHistoryInput {
  quizData: QuizGenerateResponse
  answerRecords: AnswerRecord[]
  report?: ReportGenerateResponse
  xpRewarded?: boolean
  settings?: QuizGenerationSettings
}

function isHistoryItem(value: unknown): value is LocalHistoryItem {
  if (!value || typeof value !== 'object') return false
  const item = value as Partial<LocalHistoryItem>
  return (
    typeof item.quizId === 'string' &&
    !!item.quizData &&
    Array.isArray(item.quizData.questions) &&
    Array.isArray(item.answerRecords)
  )
}

export function getHistoryList(): LocalHistoryItem[] {
  try {
    const raw = uni.getStorageSync(HISTORY_STORAGE_KEY)
    let parsed: unknown = raw
    if (typeof raw === 'string' && raw) {
      parsed = JSON.parse(raw)
    }
    if (!Array.isArray(parsed)) return []
    return parsed.filter(isHistoryItem).slice(0, MAX_HISTORY_LENGTH)
  } catch {
    return []
  }
}

function persistHistoryList(list: LocalHistoryItem[]): void {
  try {
    uni.setStorageSync(
      HISTORY_STORAGE_KEY,
      JSON.stringify(list.slice(0, MAX_HISTORY_LENGTH)),
    )
  } catch {
    // 本地存储写满等异常不阻断主流程
  }
}

export function getHistoryByQuizId(quizId: string): LocalHistoryItem | null {
  if (!quizId) return null
  return getHistoryList().find((item) => item.quizId === quizId) ?? null
}

/**
 * 新增或更新一条闯关历史（按 quizId 去重，最新在前，最多保留 20 条）。
 * 未传 report 时保留已有缓存中的 report。
 */
export function saveHistoryEntry(input: SaveHistoryInput): LocalHistoryItem {
  const existingList = getHistoryList()
  const existing = existingList.find((item) => item.quizId === input.quizData.quiz_id)

  const questionCount =
    input.quizData.questions.length > 0
      ? input.quizData.questions.length
      : input.answerRecords.length
  const correctCount = input.answerRecords.filter((record) => record.is_correct).length
  const accuracy =
    questionCount > 0 ? Math.round((correctCount / questionCount) * 100) : 0

  const item: LocalHistoryItem = {
    quizId: input.quizData.quiz_id,
    title: input.quizData.title || '未命名闯关',
    topic: input.quizData.title || '未命名闯关',
    questionCount,
    correctCount,
    accuracy,
    completedAt: existing?.completedAt ?? Date.now(),
    quizData: input.quizData,
    answerRecords: input.answerRecords,
    report: input.report ?? existing?.report,
    xpRewarded: input.xpRewarded ?? existing?.xpRewarded ?? false,
    settings: input.settings ?? existing?.settings,
  }

  const nextList = [
    item,
    ...existingList.filter((entry) => entry.quizId !== item.quizId),
  ].slice(0, MAX_HISTORY_LENGTH)
  persistHistoryList(nextList)
  return item
}
