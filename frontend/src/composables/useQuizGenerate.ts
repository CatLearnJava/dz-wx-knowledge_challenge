import { computed, ref } from 'vue'
import { waitForLogin } from '../services/modules/auth'
import {
  createQuizTask,
  getQuizTaskStatus,
  type Difficulty,
  type QuizGenerateResponse,
  type QuizTaskStatusResponse,
} from '../services/modules/quiz'
import { useHistoryStore } from '../stores/history'

// 首页闯关出题：任务创建、异步轮询、切页挂起/恢复、本地任务缓存
const CURRENT_QUIZ_KEY = 'currentQuizData'
const ANSWER_RECORDS_KEY = 'currentAnswerRecords'
const CURRENT_QUIZ_SETTINGS_KEY = 'currentQuizSettings'
const CURRENT_QUIZ_TASK_KEY = 'currentQuizTask'

// 异步出题轮询参数：渐进退避间隔（1s → 2s → 3s 封顶）、前端总等待上限（后端任务超时 240s + 缓冲）、连续失败上限
const POLL_INTERVALS_MS = [1000, 2000, 3000]
const POLL_TIMEOUT_MS = 260000
const MAX_POLL_FAILURES = 3

const LOADING_TIPS = [
  'AI 正在联网搜索题目',
  'AI 正在整理知识点',
  'AI 正在生成题目',
]
const TIP_INTERVAL_MS = 1500

export interface QuizGeneratePayload {
  input: string
  questionCount: number
  difficulty: Difficulty
  generateImages: boolean
}

interface ActiveQuizTask {
  taskId: string
  userInput: string
  questionCount: number
  difficulty: Difficulty
  generateImages: boolean
  createdAt: number
}

export function useQuizGenerate() {
  const historyStore = useHistoryStore()

  const loading = ref(false)
  const loadingTipIndex = ref(0)
  // 后端轮询返回的阶段提示（联网搜索降级/模型出题重试）；为空时回退本地轮播 tips
  const progressMessage = ref('')
  const loadingText = computed(
    () => progressMessage.value || LOADING_TIPS[loadingTipIndex.value],
  )

  let tipTimer: ReturnType<typeof setInterval> | null = null

  function startLoadingTips() {
    stopLoadingTips()
    loadingTipIndex.value = 0
    tipTimer = setInterval(() => {
      loadingTipIndex.value = (loadingTipIndex.value + 1) % LOADING_TIPS.length
    }, TIP_INTERVAL_MS)
  }

  function stopLoadingTips() {
    if (tipTimer) {
      clearInterval(tipTimer)
      tipTimer = null
    }
    loadingTipIndex.value = 0
    progressMessage.value = ''
  }

  // 当前首页出题流程令牌：发起新流程或页面卸载后，旧流程的异步响应自动失效
  let runId = 0
  // 进行中的异步出题任务（与本地缓存同步）：切页/重进时恢复轮询，避免重复创建任务
  let activeTask: ActiveQuizTask | null = null
  let pageVisible = false
  let visibleWaiters: Array<() => void> = []
  let wakePollSleep: (() => void) | null = null

  function resolveVisibleWaiters() {
    const waiters = visibleWaiters
    visibleWaiters = []
    waiters.forEach((resolve) => resolve())
  }

  function waitForPageVisible(): Promise<void> {
    if (pageVisible) return Promise.resolve()
    return new Promise((resolve) => {
      visibleWaiters.push(resolve)
    })
  }

  function markPageVisible() {
    pageVisible = true
    resolveVisibleWaiters()
  }

  function wakePollSleepNow() {
    const wake = wakePollSleep
    wakePollSleep = null
    wake?.()
  }

  function sleepForPoll(ms: number): Promise<void> {
    return new Promise((resolve) => {
      let settled = false
      let timer: ReturnType<typeof setTimeout> | null = null
      let wake: () => void = () => {}
      const finish = () => {
        if (settled) return
        settled = true
        if (timer !== null) {
          clearTimeout(timer)
          timer = null
        }
        if (wakePollSleep === wake) wakePollSleep = null
        resolve()
      }
      wake = () => finish()
      timer = setTimeout(finish, ms)
      wakePollSleep = wake
    })
  }

  function pausePagePolling() {
    pageVisible = false
    stopLoadingTips()
    wakePollSleepNow()
  }

  function persistActiveTask(task: ActiveQuizTask) {
    activeTask = task
    try {
      uni.setStorageSync(CURRENT_QUIZ_TASK_KEY, JSON.stringify(task))
    } catch (err) {
      console.warn('[quiz-task] 保存进行中任务缓存失败', err)
    }
  }

  function clearActiveTask() {
    activeTask = null
    uni.removeStorageSync(CURRENT_QUIZ_TASK_KEY)
  }

  function readStoredActiveTask(): ActiveQuizTask | null {
    try {
      const raw = uni.getStorageSync(CURRENT_QUIZ_TASK_KEY)
      if (!raw) return null
      const data = typeof raw === 'string' ? JSON.parse(raw) : raw
      if (!data || typeof data !== 'object') return null
      const task = data as Partial<ActiveQuizTask>
      const taskDifficulty = task.difficulty
      if (
        typeof task.taskId !== 'string' ||
        !task.taskId ||
        typeof task.userInput !== 'string' ||
        typeof task.questionCount !== 'number' ||
        typeof task.createdAt !== 'number' ||
        (taskDifficulty !== 'easy' &&
          taskDifficulty !== 'medium' &&
          taskDifficulty !== 'hard' &&
          taskDifficulty !== 'mixed')
      ) {
        return null
      }
      return {
        taskId: task.taskId,
        userInput: task.userInput,
        questionCount: task.questionCount,
        difficulty: taskDifficulty,
        generateImages: Boolean(task.generateImages),
        createdAt: task.createdAt,
      }
    } catch (err) {
      console.warn('[quiz-task] 读取本地任务缓存失败', err)
      return null
    }
  }

  function showGenerateError(err: unknown) {
    const message = err instanceof Error ? err.message : '生成失败，请稍后重试'
    uni.showToast({ title: message, icon: 'none', duration: 3000 })
  }

  function enterQuizPage(quizData: QuizGenerateResponse, task: ActiveQuizTask) {
    clearActiveTask()
    // 新闯关已生成，服务端历史发生变化；下次页面展示时再刷新历史列表
    historyStore.invalidate()
    // 题目数据较大，放本地存储传递，避免路由参数长度限制；同时清空上一轮答题记录
    uni.setStorageSync(CURRENT_QUIZ_KEY, JSON.stringify(quizData))
    uni.setStorageSync(
      CURRENT_QUIZ_SETTINGS_KEY,
      JSON.stringify({
        userInput: task.userInput,
        questionCount: task.questionCount,
        difficulty: task.difficulty,
        generateImages: task.generateImages,
        sourceType: 'web',
      }),
    )
    uni.removeStorageSync(ANSWER_RECORDS_KEY)
    // 配图有提示（未登录/额度不足/部分配图）时友好告知，不阻断闯关
    if (quizData.image_notice) {
      uni.showToast({
        title: quizData.image_notice,
        icon: 'none',
        duration: 3000,
      })
    }
    uni.navigateTo({ url: '/pages/quiz/index' })
  }

  async function pollQuizTask(
    task: ActiveQuizTask,
    currentRunId: number,
  ): Promise<QuizGenerateResponse | null> {
    let failures = 0
    let pollAttempt = 0
    const nextPollDelay = () => {
      const delay =
        POLL_INTERVALS_MS[Math.min(pollAttempt, POLL_INTERVALS_MS.length - 1)]
      pollAttempt += 1
      return delay
    }

    while (true) {
      if (currentRunId !== runId) return null
      // 页面不可见时挂起轮询；回到首页后从同一任务继续，不新建任务
      await waitForPageVisible()
      if (currentRunId !== runId) return null
      if (Date.now() - task.createdAt > POLL_TIMEOUT_MS) {
        throw new Error('生成超时，请稍后重试')
      }

      let statusRes: QuizTaskStatusResponse
      try {
        statusRes = await getQuizTaskStatus(task.taskId)
        failures = 0
      } catch (err) {
        if (currentRunId !== runId) return null
        failures += 1
        if (failures >= MAX_POLL_FAILURES) throw err
        await sleepForPoll(nextPollDelay())
        continue
      }
      if (currentRunId !== runId) return null
      // 请求返回期间页面被隐藏时，等回到首页再处理终态，避免后台自动跳转
      if (!pageVisible) {
        await waitForPageVisible()
        if (currentRunId !== runId) return null
      }
      // 展示后端阶段提示（搜索降级/模型重试）；无提示时回退本地轮播 tips
      progressMessage.value = statusRes.progress_message ?? ''

      if (statusRes.status === 'completed') {
        if (!statusRes.result) {
          throw new Error('生成结果异常，请稍后重试')
        }
        return statusRes.result
      }
      if (statusRes.status === 'failed') {
        throw new Error(statusRes.error_message || '生成失败，请稍后重试')
      }

      await sleepForPoll(nextPollDelay())
    }
  }

  async function continueWithTask(
    task: ActiveQuizTask,
    currentRunId: number,
  ): Promise<void> {
    try {
      const result = await pollQuizTask(task, currentRunId)
      if (currentRunId !== runId || !result) return
      enterQuizPage(result, task)
    } catch (err) {
      if (currentRunId !== runId) return
      clearActiveTask()
      showGenerateError(err)
    } finally {
      if (currentRunId === runId) {
        stopLoadingTips()
        loading.value = false
      }
    }
  }

  function resumeStoredTaskIfNeeded() {
    if (loading.value) return
    const stored = activeTask ?? readStoredActiveTask()
    if (!stored) return
    if (Date.now() - stored.createdAt > POLL_TIMEOUT_MS) {
      clearActiveTask()
      return
    }
    activeTask = stored
    const currentRunId = ++runId
    loading.value = true
    startLoadingTips()
    void continueWithTask(stored, currentRunId)
  }

  function cancelActiveFlowForUnload() {
    pageVisible = false
    runId += 1
    resolveVisibleWaiters()
    wakePollSleepNow()
    stopLoadingTips()
    loading.value = false
  }

  async function handleGenerate(payload: QuizGeneratePayload) {
    if (loading.value) return
    const trimmed = payload.input.trim()
    if (!trimmed) {
      uni.showToast({ title: '请输入学习内容', icon: 'none' })
      return
    }

    // 固定本次任务参数：轮询期间用户改动输入不影响当前任务与恢复后的设置
    const taskInput = trimmed
    const taskQuestionCount = payload.questionCount
    const taskDifficulty = payload.difficulty
    const taskGenerateImages = Boolean(payload.generateImages)
    const currentRunId = ++runId

    loading.value = true
    startLoadingTips()
    try {
      // 等待启动时的自动 mock 登录结束，保证首个请求尽量带上 token
      await waitForLogin()
      if (currentRunId !== runId) return
      const created = await createQuizTask(
        taskInput,
        taskQuestionCount,
        taskDifficulty,
        { generateImages: taskGenerateImages },
      )
      if (currentRunId !== runId) return

      const task: ActiveQuizTask = {
        taskId: created.task_id,
        userInput: taskInput,
        questionCount: taskQuestionCount,
        difficulty: taskDifficulty,
        generateImages: taskGenerateImages,
        createdAt: Date.now(),
      }
      persistActiveTask(task)
      await continueWithTask(task, currentRunId)
    } catch (err) {
      if (currentRunId !== runId) return
      clearActiveTask()
      showGenerateError(err)
    } finally {
      if (currentRunId === runId) {
        stopLoadingTips()
        loading.value = false
      }
    }
  }

  function handlePageShow() {
    markPageVisible()
    // 回到首页时清理可能残留的未完成闯关缓存（异常退出/被系统回收等场景的兜底）
    uni.removeStorageSync(CURRENT_QUIZ_KEY)
    uni.removeStorageSync(ANSWER_RECORDS_KEY)
    uni.removeStorageSync(CURRENT_QUIZ_SETTINGS_KEY)
    if (loading.value) {
      // 切页前正在出题：恢复 loading 提示，轮询会从挂起处继续
      startLoadingTips()
    } else {
      // 应用重启/重新进入且存在未完成任务：恢复轮询而不是重新创建任务
      resumeStoredTaskIfNeeded()
    }
  }

  function handlePageHide() {
    pausePagePolling()
  }

  function handlePageUnload() {
    cancelActiveFlowForUnload()
  }

  return {
    loading,
    loadingText,
    handleGenerate,
    handlePageShow,
    handlePageHide,
    handlePageUnload,
  }
}
