/**
 * 历史记录 Store：首页最近闯关与「我的」页分页列表共享缓存。
 *
 * 何时调用：
 * - 页面 onShow 调用 loadRecent() / loadMyFirstPage()：已加载则直接复用，不重复请求；
 * - 我的页触底加载调用 loadMyNextPage()；
 * - 新闯关完成、报告生成后调用 invalidate()，下次进入页面再重新拉取。
 */

import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import {
  getQuizHistory,
  type ServerHistoryItem,
} from '../services/modules/history'

const RECENT_PAGE_SIZE = 4
const MY_PAGE_SIZE = 10

export const useHistoryStore = defineStore('history', () => {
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
