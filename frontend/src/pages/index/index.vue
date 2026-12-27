<script setup lang="ts">
import { computed, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { onHide, onShow, onUnload } from '@dcloudio/uni-app'
import { waitForLogin } from '../../services/modules/auth'
import { isLoggedIn } from '../../services/api'
import {
  createQuizTask,
  getQuizTaskStatus,
  type Difficulty,
  type QuizGenerateResponse,
  type QuizTaskStatusResponse,
} from '../../services/modules/quiz'
import { getHistoryList } from '../../utils/quiz-history'
import { useTheme } from '../../composables/useTheme'
import { useUserStore } from '../../stores/user'
import { useHistoryStore } from '../../stores/history'
import {
  debounce as vDebounce,
  createDebouncedHandler,
} from '../../directives/debounce'
import AppTabbar from '../../components/app-tabbar/app-tabbar.vue'
import XpPill from '../../components/xp-pill/xp-pill.vue'
import TipCard from '../../components/tip-card/tip-card.vue'

// 正式首页（闯关 tab）：输入学习内容 → 出题 → 进入闯关；展示最近闯关（登录态服务端 / 游客态本地）与学习小贴士
const CURRENT_QUIZ_KEY = 'currentQuizData'
const ANSWER_RECORDS_KEY = 'currentAnswerRecords'
const CURRENT_QUIZ_SETTINGS_KEY = 'currentQuizSettings'
const CURRENT_QUIZ_TASK_KEY = 'currentQuizTask'

// 异步出题轮询参数：渐进退避间隔（1s → 2s → 3s 封顶）、前端总等待上限（后端任务超时 180s + 缓冲）、连续失败上限
const POLL_INTERVALS_MS = [1000, 2000, 3000]
const POLL_TIMEOUT_MS = 200000
const MAX_POLL_FAILURES = 3

const LOADING_TIPS = [
  'AI 正在联网搜索题目',
  'AI 正在整理知识点',
  'AI 正在生成题目',
]
const TIP_INTERVAL_MS = 1500

const TIPS = [
  { icon: '🎯', text: '每天坚持闯关一次，知识积累看得见' },
  { icon: '📝', text: '完成闯关后查看报告，重点复习薄弱知识点' },
  { icon: '⭐', text: '答对越多，经验值涨得越快哦' },
]

const { themeClass, applyNativeTheme } = useTheme()
const userStore = useUserStore()
const { userInfo } = storeToRefs(userStore)
const historyStore = useHistoryStore()

interface HistoryCardItem {
  quizId: string
  title: string
  accuracy: number
  questionCount: number
}

interface ActiveQuizTask {
  taskId: string
  userInput: string
  questionCount: number
  difficulty: Difficulty
  createdAt: number
}

const inputValue = ref('')
const loading = ref(false)
const loadingTipIndex = ref(0)
// 后端轮询返回的阶段提示（联网搜索降级/模型出题重试）；为空时回退本地轮播 tips
const progressMessage = ref('')
const historyList = ref<HistoryCardItem[]>([])

const questionCountOptions = [3, 4, 5, 6, 7, 8, 9, 10]
const questionCountLabels = questionCountOptions.map((count) => `${count} 题`)
const questionCount = ref(5)
const questionCountIndex = computed(() =>
  Math.max(0, questionCountOptions.indexOf(questionCount.value)),
)

const difficultyOptions: Array<{ label: string; value: Difficulty }> = [
  { label: '混合', value: 'mixed' },
  { label: '简单', value: 'easy' },
  { label: '中等', value: 'medium' },
  { label: '困难', value: 'hard' },
]
const difficultyLabels = difficultyOptions.map((item) => item.label)
const difficulty = ref<Difficulty>('mixed')
const difficultyIndex = computed(() =>
  Math.max(
    0,
    difficultyOptions.findIndex((item) => item.value === difficulty.value),
  ),
)
const difficultyLabel = computed(
  () => difficultyOptions[difficultyIndex.value]?.label ?? '混合',
)

const nickname = computed(() => userInfo.value.nickname || '学习者')
const avatarFallbackText = computed(() => nickname.value.slice(0, 1) || '学')
const loadingTip = computed(() => LOADING_TIPS[loadingTipIndex.value])
const loadingText = computed(() => progressMessage.value || loadingTip.value)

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
    }),
  )
  uni.removeStorageSync(ANSWER_RECORDS_KEY)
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

function loadLocalRecentHistory() {
  historyList.value = getHistoryList()
    .slice(0, 4)
    .map((item) => ({
      quizId: item.quizId,
      title: item.title,
      accuracy: item.accuracy,
      questionCount: item.questionCount,
    }))
}

async function loadRecentHistory() {
  // 先按当前登录态快速展示：登录态等待登录结果后以服务端为准，游客态展示本地缓存
  if (!isLoggedIn.value) loadLocalRecentHistory()
  await waitForLogin()
  if (!isLoggedIn.value) {
    loadLocalRecentHistory()
    return
  }
  try {
    // Store 命中缓存时不会重复请求 /users/quizzes；仅在首次/失效后重新拉取
    const items = await historyStore.loadRecent()
    historyList.value = items.map((item) => ({
      quizId: item.quiz_id,
      title: item.title,
      accuracy: Math.round(item.accuracy),
      questionCount: item.question_count,
    }))
  } catch {
    // 登录态服务端请求失败：保留当前已有列表（首次为空时回退本地缓存）不阻塞首页
    if (historyList.value.length === 0) loadLocalRecentHistory()
  }
}

onShow(() => {
  applyNativeTheme()
  markPageVisible()
  // 回到首页时清理可能残留的未完成闯关缓存（异常退出/被系统回收等场景的兜底）
  uni.removeStorageSync(CURRENT_QUIZ_KEY)
  uni.removeStorageSync(ANSWER_RECORDS_KEY)
  uni.removeStorageSync(CURRENT_QUIZ_SETTINGS_KEY)
  void loadRecentHistory()
  if (loading.value) {
    // 切页前正在出题：恢复 loading 提示，轮询会从挂起处继续
    startLoadingTips()
  } else {
    // 应用重启/重新进入且存在未完成任务：恢复轮询而不是重新创建任务
    resumeStoredTaskIfNeeded()
  }
})

onHide(() => {
  pausePagePolling()
})

onUnload(() => {
  cancelActiveFlowForUnload()
})

function handleQuestionCountChange(event: { detail: { value: string | number } }) {
  const index = Number(event.detail.value)
  const count = questionCountOptions[index]
  if (count) questionCount.value = count
}

function handleDifficultyChange(event: { detail: { value: string | number } }) {
  const index = Number(event.detail.value)
  const item = difficultyOptions[index]
  if (item) difficulty.value = item.value
}

async function handleGenerate() {
  if (loading.value) return
  const trimmed = inputValue.value.trim()
  if (!trimmed) {
    uni.showToast({ title: '请输入学习内容', icon: 'none' })
    return
  }

  // 固定本次任务参数：轮询期间用户改动输入不影响当前任务与恢复后的设置
  const taskInput = trimmed
  const taskQuestionCount = questionCount.value
  const taskDifficulty = difficulty.value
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
    )
    if (currentRunId !== runId) return

    const task: ActiveQuizTask = {
      taskId: created.task_id,
      userInput: taskInput,
      questionCount: taskQuestionCount,
      difficulty: taskDifficulty,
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

// 小程序端不支持自定义指令编译，使用同一份指令文件夹里的防抖函数兜底
const handleGenerateDebounced = createDebouncedHandler(() => {
  void handleGenerate()
}, 300)

function handleHistoryClick(item: HistoryCardItem) {
  uni.navigateTo({
    url: `/pages/report/index?quiz_id=${encodeURIComponent(item.quizId)}`,
  })
}
</script>

<template>
  <view class="page-root index-page" :class="themeClass">
    <view class="page-container">
      <!-- 顶部问候卡 -->
      <view class="greeting-bar">
        <view class="greeting-bar__left">
          <view class="avatar">
            <image
              v-if="userInfo.avatar_url"
              class="avatar__img"
              :src="userInfo.avatar_url"
              mode="aspectFill"
            />
            <text v-else class="avatar__text">{{ avatarFallbackText }}</text>
          </view>
          <text class="greeting-bar__hello">你好，{{ nickname }}</text>
        </view>
        <xp-pill v-if="isLoggedIn" :label="userInfo.total_xp" />
        <view v-else class="guest-pill">
          <text>游客模式</text>
        </view>
      </view>

      <text class="page-title">今天想闯哪一关？</text>

      <!-- 输入卡片 -->
      <view class="input-card">
        <view class="input-card__head">
          <text class="input-label">输入你想学的内容</text>
          <view class="fish-icon">
            <text>🐟</text>
          </view>
        </view>

        <view class="input-box">
          <textarea
            v-model="inputValue"
            class="input-area"
            placeholder="例如：Python 函数基础，帮我出几道题巩固一下"
            :maxlength="2000"
            auto-height
          />
        </view>

        <view class="option-row" :class="{ 'is-disabled': loading }">
          <picker
            class="select-field"
            mode="selector"
            :range="questionCountLabels"
            :value="questionCountIndex"
            :disabled="loading"
            @change="handleQuestionCountChange"
          >
            <view class="select-field__inner">
              <text class="select-field__label">题量</text>
              <view class="select-field__value">
                <text class="select-field__text">{{ questionCount }} 题</text>
                <text class="select-field__arrow">▾</text>
              </view>
            </view>
          </picker>

          <view class="option-row__divider" />

          <picker
            class="select-field"
            mode="selector"
            :range="difficultyLabels"
            :value="difficultyIndex"
            :disabled="loading"
            @change="handleDifficultyChange"
          >
            <view class="select-field__inner">
              <text class="select-field__label">难度</text>
              <view class="select-field__value">
                <text class="select-field__text">{{ difficultyLabel }}</text>
                <text class="select-field__arrow">▾</text>
              </view>
            </view>
          </picker>
        </view>

        <!-- #ifdef H5 -->
        <view
          class="btn-primary generate-btn"
          :class="{ 'is-loading': loading }"
          v-debounce="{ handler: handleGenerate, delay: 300 }"
        >
          <template v-if="loading">
            <text class="generate-btn__text">{{ loadingText }}</text>
            <view class="loading-dots">
              <view
                v-for="n in 3"
                :key="n"
                class="loading-dots__dot"
                :style="{ animationDelay: `${(n - 1) * 0.18}s` }"
              />
            </view>
          </template>
          <template v-else>
            <text class="generate-btn__arrow">→</text>
            <text class="generate-btn__text">开始生成题目</text>
          </template>
        </view>
        <!-- #endif -->
        <!-- #ifndef H5 -->
        <view
          class="btn-primary generate-btn"
          :class="{ 'is-loading': loading }"
          @click="handleGenerateDebounced"
        >
          <template v-if="loading">
            <text class="generate-btn__text">{{ loadingText }}</text>
            <view class="loading-dots">
              <view
                v-for="n in 3"
                :key="n"
                class="loading-dots__dot"
                :style="{ animationDelay: `${(n - 1) * 0.18}s` }"
              />
            </view>
          </template>
          <template v-else>
            <text class="generate-btn__arrow">→</text>
            <text class="generate-btn__text">开始生成题目</text>
          </template>
        </view>
        <!-- #endif -->
      </view>

      <!-- 最近闯关（登录态服务端 / 游客态本地缓存） -->
      <view v-if="historyList.length > 0" class="history-section">
        <text class="section-title">最近闯关</text>
        <view class="history-grid">
          <view
            v-for="item in historyList"
            :key="item.quizId"
            class="history-card"
            @click="handleHistoryClick(item)"
          >
            <view class="history-card__head">
              <view class="history-card__badge">
                <text>✓</text>
              </view>
              <text class="history-card__title">{{ item.title }}</text>
            </view>
            <text class="history-card__meta">
              正确率 {{ item.accuracy }}% · {{ item.questionCount }} 题
            </text>
          </view>
        </view>
      </view>

      <!-- 学习小贴士 -->
      <view class="tips-section">
        <text class="section-title">💡 学习小贴士</text>
        <tip-card
          v-for="(tip, index) in TIPS"
          :key="index"
          :icon="tip.icon"
          :text="tip.text"
        />
      </view>
    </view>

    <app-tabbar active="index" />
  </view>
</template>

<style lang="scss" scoped>
.index-page {
  min-height: 100vh;
  padding-bottom: calc(128rpx + env(safe-area-inset-bottom));
}

.greeting-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14rpx 22rpx;
  margin-bottom: 28rpx;
  border-radius: var(--radius-pill);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
}

.greeting-bar__left {
  display: flex;
  align-items: center;
}

.avatar {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 56rpx;
  height: 56rpx;
  margin-right: 14rpx;
  border-radius: 50%;
  border: 2rpx solid var(--color-primary-soft-border);
  background-color: var(--color-primary-soft);
}

.avatar__img {
  width: 100%;
  height: 100%;
}

.avatar__text {
  font-size: 26rpx;
  font-weight: 700;
  color: var(--color-primary);
}

.greeting-bar__hello {
  font-size: 28rpx;
  color: var(--color-text);
  font-weight: 500;
}

.page-title {
  display: block;
  margin-bottom: 24rpx;
  font-size: 44rpx;
  font-weight: 800;
  line-height: 1.3;
  color: var(--color-text);
}

.input-card {
  padding: 24rpx;
  margin-bottom: 32rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.input-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16rpx;
}

.input-label {
  padding: 8rpx 20rpx;
  border-radius: var(--radius-pill);
  border: 2rpx solid var(--color-primary-soft-border);
  background-color: var(--color-primary-soft);
  color: var(--color-primary);
  font-size: 24rpx;
  font-weight: 600;
}

.fish-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 64rpx;
  height: 64rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  font-size: 34rpx;
}

.input-box {
  margin-bottom: 20rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
}

.input-area {
  width: 100%;
  min-height: 150rpx;
  padding: 20rpx;
  box-sizing: border-box;
  font-size: 28rpx;
  line-height: 1.6;
  color: var(--color-text);
}

.option-row {
  display: flex;
  align-items: stretch;
  margin-bottom: 8rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  overflow: hidden;
}

.option-row.is-disabled {
  opacity: 0.6;
  pointer-events: none;
}

.option-row__divider {
  width: 2rpx;
  margin: 16rpx 0;
  background-color: var(--color-border);
}

.select-field {
  flex: 1;
  min-width: 0;
}

.select-field__inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18rpx 24rpx;
}

.select-field__label {
  font-size: 24rpx;
  color: var(--color-text-secondary);
}

.select-field__value {
  display: flex;
  align-items: center;
  color: var(--color-primary);
}

.select-field__text {
  font-size: 26rpx;
  font-weight: 600;
}

.select-field__arrow {
  margin-left: 6rpx;
  font-size: 22rpx;
  line-height: 1;
  color: var(--color-text-tertiary);
}

.generate-btn {
  margin-top: 12rpx;
}

.generate-btn__arrow {
  margin-right: 10rpx;
  font-size: 30rpx;
  font-weight: 700;
}

.generate-btn__text {
  font-size: 30rpx;
  font-weight: 700;
}

.generate-btn.is-loading {
  animation: soft-pulse 1.6s ease-in-out infinite;
}

.loading-dots {
  display: flex;
  align-items: center;
  margin-left: 8rpx;
}

.loading-dots__dot {
  width: 10rpx;
  height: 10rpx;
  margin-left: 6rpx;
  border-radius: 50%;
  background-color: var(--color-on-primary);
  animation: dot-bounce 1s ease-in-out infinite;
}

@keyframes soft-pulse {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.84;
  }
}

@keyframes dot-bounce {
  0%,
  80%,
  100% {
    opacity: 0.35;
    transform: translateY(0);
  }
  40% {
    opacity: 1;
    transform: translateY(-6rpx);
  }
}

.section-title {
  display: block;
  margin-bottom: 18rpx;
  font-size: 30rpx;
  font-weight: 700;
  color: var(--color-text);
}

.history-section {
  margin-bottom: 28rpx;
}

.history-grid {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
}

.history-card {
  width: calc(50% - 10rpx);
  margin-bottom: 20rpx;
  padding: 20rpx;
  box-sizing: border-box;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.history-card__head {
  display: flex;
  align-items: flex-start;
  margin-bottom: 14rpx;
}

.history-card__badge {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 32rpx;
  height: 32rpx;
  margin-top: 4rpx;
  margin-right: 8rpx;
  border-radius: 50%;
  border: 2rpx solid var(--color-primary-soft-border);
  background-color: var(--color-primary-soft);
  color: var(--color-primary);
  font-size: 20rpx;
  font-weight: 700;
}

.history-card__title {
  flex: 1;
  font-size: 26rpx;
  font-weight: 700;
  line-height: 1.4;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.history-card__meta {
  font-size: 22rpx;
  color: var(--color-text-tertiary);
}

.tips-section {
  margin-top: 8rpx;
}
</style>
