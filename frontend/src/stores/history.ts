/**
 * 历史记录 Store：
 * 1. 登录态服务端历史列表缓存（首页最近 4 条 + 「我的」页分页 10 条）；
 * 2. 本地完整闯关历史（游客展示、报告缓存、历史回看），统一由 Pinia 管理并持久化到本地存储。
 *
 * 何时调用：
 * - 页面 onShow 调用 loadRecent() / loadMyFirstPage()：已加载则直接复用，不重复请求；
 * - 我的页触底加载调用 loadMyNextPage()；
 * - 新闯关完成、报告生成后调用 invalidate()，下次进入页面再重新拉取服务端列表；
 * - 闯关提交/报告生成后调用 saveLocalEntry()，本地历史直接更新。
 */

import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import {
  getQuizHistory,
  type ServerHistoryItem,
} from '../services/modules/history'
import type {
  AnswerRecord,
  Difficulty,
  QuizGenerateResponse,
} from '../services/modules/quiz'
import type { ReportGenerateResponse } from '../services/modules/report'

const RECENT_PAGE_SIZE = 4
const MY_PAGE_SIZE = 10
const HISTORY_STORAGE_KEY = 'localQuizHistory'
const MAX_HISTORY_LENGTH = 20

export interface QuizGenerationSettings {
  userInput: string
  questionCount: number
  difficulty: Difficulty
  /** 知识库出题参数：docId 非空表示基于文档出题 */
  docId?: string
  docFileName?: string
  useWebSearch?: boolean
  /** 是否开启题目 AI 配图 */
  generateImages?: boolean
  /** 出题来源：web / knowledge / knowledge_web */
  sourceType?: string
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

export interface SaveLocalHistoryInput {
  quizData: QuizGenerateResponse
  answerRecords: AnswerRecord[]
  report?: ReportGenerateResponse
  xpRewarded?: boolean
  settings?: QuizGenerationSettings
}

function isLocalHistoryItem(value: unknown): value is LocalHistoryItem {
  if (!value || typeof value !== 'object') return false
  const item = value as Partial<LocalHistoryItem>
  return (
    typeof item.quizId === 'string' &&
    !!item.quizData &&
    Array.isArray(item.quizData.questions) &&
    Array.isArray(item.answerRecords)
  )
}

function readLocalHistory(): LocalHistoryItem[] {
  try {
    const raw = uni.getStorageSync(HISTORY_STORAGE_KEY)
    let parsed: unknown = raw
    if (typeof raw === 'string' && raw) {
      parsed = JSON.parse(raw)
    }
    if (!Array.isArray(parsed)) return []
    return parsed
      .filter(isLocalHistoryItem)
      .slice(0, MAX_HISTORY_LENGTH)
  } catch {
    return []
  }
}

function persistLocalHistory(list: LocalHistoryItem[]): void {
  try {
    uni.setStorageSync(
      HISTORY_STORAGE_KEY,
      JSON.stringify(list.slice(0, MAX_HISTORY_LENGTH)),
    )
  } catch {
    // 本地存储写满等异常不阻断主流程
  }
}

export const useHistoryStore = defineStore('history', () => {
  // ---- 本地完整闯关历史（游客态展示、报告/历史回看缓存） ----
  const localItems = ref<LocalHistoryItem[]>(readLocalHistory())

  function getLocalByQuizId(quizId: string): LocalHistoryItem | null {
    if (!quizId) return null
    return localItems.value.find((item) => item.quizId === quizId) ?? null
  }

  /**
   * 新增或更新一条本地闯关历史（按 quizId 去重，最新在前，最多保留 20 条）。
   * 未传 report 时保留已有缓存中的 report。
   */
  function saveLocalEntry(input: SaveLocalHistoryInput): LocalHistoryItem {
    const existing = localItems.value.find(
      (item) => item.quizId === input.quizData.quiz_id,
    )
    const questionCount =
      input.quizData.questions.length > 0
        ? input.quizData.questions.length
        : input.answerRecords.length
    const correctCount = input.answerRecords.filter(
      (record) => record.is_correct,
    ).length
    const accuracy =
      questionCount > 0
        ? Math.round((correctCount / questionCount) * 100)
        : 0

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
      ...localItems.value.filter((entry) => entry.quizId !== item.quizId),
    ].slice(0, MAX_HISTORY_LENGTH)
    localItems.value = nextList
    persistLocalHistory(nextList)
    return item
  }

  // ---- 服务端历史列表缓存（登录态） ----
  const recentItems = ref<ServerHistoryItem[]>([])
  const recentLoaded = ref(false)
  let recentTask: Promise<ServerHistoryItem[]> | null = null

  const myItems = ref<ServerHistoryItem[]>([])
  const myTotal = ref(0)
  const myPage = ref(0)
  const myLoaded = ref(false)
  const myLoading = ref(false)
  let myFirstTask: Promise<ServerHistoryItem[]> | null = null

  const hasMore = computed(
    () => myLoaded.value && myItems.value.length < myTotal.value,
  )

  async function loadRecent(force = false): Promise<ServerHistoryItem[]> {
    if (!force && recentLoaded.value) return recentItems.value
    if (recentTask) return recentTask
    recentTask = (async () => {
      const data = await getQuizHistory(1, RECENT_PAGE_SIZE)
      recentItems.value = data.items
      recentLoaded.value = true
      return data.items
    })().finally(() => {
      recentTask = null
    })
    return recentTask
  }

  async function loadMyFirstPage(force = false): Promise<ServerHistoryItem[]> {
    if (!force && myLoaded.value) return myItems.value
    if (myFirstTask) return myFirstTask
    myFirstTask = (async () => {
      const data = await getQuizHistory(1, MY_PAGE_SIZE)
      myItems.value = data.items
      myTotal.value = data.total
      myPage.value = data.page
      myLoaded.value = true
      return data.items
    })().finally(() => {
      myFirstTask = null
    })
    return myFirstTask
  }

  async function loadMyNextPage(): Promise<void> {
    if (
      !myLoaded.value ||
      myLoading.value ||
      myItems.value.length >= myTotal.value
    ) {
      return
    }
    myLoading.value = true
    try {
      const data = await getQuizHistory(myPage.value + 1, MY_PAGE_SIZE)
      const existingIds = new Set(myItems.value.map((item) => item.quiz_id))
      const appended = data.items.filter((item) => !existingIds.has(item.quiz_id))
      myItems.value = [...myItems.value, ...appended]
      myTotal.value = data.total
      myPage.value = data.page
    } catch (err) {
      console.warn('[history-store] 加载更多历史失败', err)
    } finally {
      myLoading.value = false
    }
  }

  /** 标记服务端历史已过期；下次页面展示时再重新请求，不立即清空旧列表。 */
  function invalidate(): void {
    recentLoaded.value = false
    myLoaded.value = false
  }

  return {
    localItems,
    getLocalByQuizId,
    saveLocalEntry,
    recentItems,
    recentLoaded,
    myItems,
    myTotal,
    myPage,
    myLoaded,
    myLoading,
    hasMore,
    loadRecent,
    loadMyFirstPage,
    loadMyNextPage,
    invalidate,
  }
})
