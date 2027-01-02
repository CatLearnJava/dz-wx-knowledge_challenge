import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { isLoggedIn } from '../services/api'
import { waitForLogin } from '../services/modules/auth'
import {
  getQuizSourceLabel,
  type ServerHistoryItem,
} from '../services/modules/history'
import type { QuizGenerationSettings } from '../stores/history'
import { useHistoryStore } from '../stores/history'

export interface HistoryCardItem {
  quizId: string
  title: string
  accuracy: number
  questionCount: number
  sourceType: string
  sourceLabel: string
  dateLabel: string
}

function resolveLocalSourceType(settings?: QuizGenerationSettings): string {
  if (settings?.sourceType) return settings.sourceType
  if (settings?.docId) return settings.useWebSearch ? 'knowledge_web' : 'knowledge'
  if (settings?.userInput?.startsWith('请基于我上传的知识库文档《')) {
    return 'knowledge'
  }
  return 'web'
}

function formatHistoryDate(value: string | number): string {
  if (typeof value === 'number') {
    const date = new Date(value)
    if (Number.isNaN(date.getTime())) return ''
    const pad = (num: number) => String(num).padStart(2, '0')
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
  }
  const text = (value || '').trim()
  if (!text) return ''
  const matched = text.match(/^(\d{4}-\d{2}-\d{2})/)
  if (matched) return matched[1]
  const date = new Date(text)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (num: number) => String(num).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function mapServerItem(item: ServerHistoryItem): HistoryCardItem {
  const sourceType = item.source_type || 'web'
  return {
    quizId: item.quiz_id,
    title: item.title,
    accuracy: Math.round(item.accuracy),
    questionCount: item.question_count,
    sourceType,
    sourceLabel: getQuizSourceLabel(sourceType),
    dateLabel: formatHistoryDate(item.created_at),
  }
}

export function useProfileHistory() {
  const historyStore = useHistoryStore()
  const {
    localItems,
    myItems,
    myLoading,
    hasMore: storeHasMore,
  } = storeToRefs(historyStore)

  const historyList = computed<HistoryCardItem[]>(() => {
    if (isLoggedIn.value) return myItems.value.map(mapServerItem)
    return localItems.value.map((item) => {
      const sourceType = resolveLocalSourceType(item.settings)
      return {
        quizId: item.quizId,
        title: item.title,
        accuracy: item.accuracy,
        questionCount: item.questionCount,
        sourceType,
        sourceLabel: getQuizSourceLabel(sourceType),
        dateLabel: formatHistoryDate(item.completedAt),
      }
    })
  })

  const hasMore = computed(() => isLoggedIn.value && storeHasMore.value)
  const loadingHistory = computed(() => myLoading.value)

  async function refreshHistory() {
    if (!isLoggedIn.value) return
    await waitForLogin()
    if (!isLoggedIn.value) return
    try {
      // Store 命中缓存时不重复请求；仅首次进入或历史失效后重新拉取
      await historyStore.loadMyFirstPage()
    } catch {
      // 登录态服务端请求失败：保留当前已有列表
    }
  }

  async function handleLoadMore() {
    if (!isLoggedIn.value || !hasMore.value || loadingHistory.value) return
    await historyStore.loadMyNextPage()
  }

  return {
    historyList,
    hasMore,
    loadingHistory,
    refreshHistory,
    handleLoadMore,
  }
}
