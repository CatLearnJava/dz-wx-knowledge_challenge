<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow, onUnload } from '@dcloudio/uni-app'
import { waitForLogin } from '../../services/modules/auth'
import { isLoggedIn } from '../../services/api'
import {
  generateReport,
  type ReportGenerateResponse,
} from '../../services/modules/report'
import { getQuizDetail } from '../../services/modules/history'
import {
  createQuizTask,
  generateQuiz,
  getQuizTaskStatus,
  type AnswerRecord,
  type Question,
  type QuizGenerateResponse,
  type QuizTaskStatusResponse,
} from '../../services/modules/quiz'
import { useTheme } from '../../composables/useTheme'
import { useUserStore } from '../../stores/user'
import {
  useHistoryStore,
  type QuizGenerationSettings,
} from '../../stores/history'
import AccuracyRing from '../../components/accuracy-ring/accuracy-ring.vue'
import ReportSectionCard from '../../components/report-section-card/report-section-card.vue'
import XpPill from '../../components/xp-pill/xp-pill.vue'

// 通关报告页：支持从闯关页（current* 存储）、本地历史或服务端历史（?quiz_id=xxx）进入；
// 本地下次命中缓存 report 时直接展示；服务端历史通过详情接口回看，不重复调用 LLM。
const CURRENT_QUIZ_KEY = 'currentQuizData'
const ANSWER_RECORDS_KEY = 'currentAnswerRecords'
const CURRENT_QUIZ_SETTINGS_KEY = 'currentQuizSettings'
const POLL_INTERVALS_MS = [1000, 2000, 3000]
const POLL_TIMEOUT_MS = 200000
const MAX_POLL_FAILURES = 3
const KNOWLEDGE_INPUT_PREFIX = '请基于我上传的知识库文档《'

const { themeClass, applyNativeTheme } = useTheme()
const userStore = useUserStore()
const historyStore = useHistoryStore()

const loading = ref(false)
const detailLoading = ref(false)
const regenerating = ref(false)
const errorMessage = ref('')
const canRetry = ref(false)
const report = ref<ReportGenerateResponse | null>(null)
const quizData = ref<QuizGenerateResponse | null>(null)
const answerRecords = ref<AnswerRecord[]>([])
// 本次报告是否在登录态生成并结算了 XP；游客态或旧缓存无此标记时不展示加经验
const xpRewarded = ref(false)
// 服务端历史详情返回的原始主题输入（用户输入），用于“再来一组”复用
const serverUserInput = ref('')
const serverSourceType = ref('')
const serverDocId = ref('')
const serverDocFileName = ref('')
const serverUseWebSearch = ref(false)
const currentRouteQuizId = ref('')
let regenRunId = 0

const questions = computed<Question[]>(() => quizData.value?.questions ?? [])
const totalCount = computed(
  () => answerRecords.value.length || questions.value.length,
)
const correctCount = computed(
  () => answerRecords.value.filter((record) => record.is_correct).length,
)
const wrongCount = computed(() => Math.max(0, totalCount.value - correctCount.value))
// 与后端 XP 规则一致：10 + 答对题数 * 2
const gainXp = computed(() => 10 + correctCount.value * 2)
const xpUnsettledLabel = computed(() =>
  isLoggedIn.value ? '本局未结算经验' : '游客模式 · 不累计经验',
)

const displayAccuracy = computed(() => {
  const value = report.value?.accuracy
  if (typeof value === 'number' && Number.isFinite(value)) {
    return Math.min(100, Math.max(0, Math.round(value)))
  }
  if (totalCount.value > 0) {
    return Math.round((correctCount.value / totalCount.value) * 100)
  }
  return 0
})

const isSteady = computed(() => displayAccuracy.value >= 60)
const reportTitle = computed(() =>
  isSteady.value ? '你这局学得很稳' : '有进步空间，加油！',
)
const reportTitleEmoji = computed(() => (isSteady.value ? '👍' : '📚'))
const masteryText = computed(() => {
  const firstParagraph = report.value?.three_line_summary?.[0]
  return firstParagraph || '继续巩固知识点，稳扎稳打。'
})

const reviewItems = computed(() => {
  const recordMap = new Map(
    answerRecords.value.map((record) => [record.question_id, record]),
  )
  return questions.value.map((question, index) => ({
    id: question.id,
    order: index + 1,
    stem: question.stem,
    explanation: question.explanation,
    isCorrect: recordMap.get(question.id)?.is_correct ?? false,
  }))
})

function readStorage<T>(key: string): T | null {
  try {
    const cached = uni.getStorageSync(key)
    if (typeof cached === 'string' && cached) {
      return JSON.parse(cached) as T
    }
    if (cached && typeof cached === 'object') {
      return cached as T
    }
  } catch {
    return null
  }
  return null
}

onShow(() => {
  applyNativeTheme()
})

onUnload(() => {
  // 离开报告页后终止“再来一组”的异步轮询回写
  regenRunId += 1
})

onLoad((options) => {
  const routeQuizId =
    typeof options?.quiz_id === 'string' && options.quiz_id
      ? decodeURIComponent(options.quiz_id)
      : ''

  if (routeQuizId) {
    currentRouteQuizId.value = routeQuizId
    const item = historyStore.getLocalByQuizId(routeQuizId)
    if (item) {
      quizData.value = item.quizData
      answerRecords.value = item.answerRecords
      xpRewarded.value = Boolean(item.xpRewarded)
      if (item.report) {
        report.value = item.report
      } else {
        void fetchReport()
      }
      return
    }
    // 本地没有缓存：按服务端历史详情回看（不重复调用 LLM，也不写回本地历史）
    void loadServerDetail(routeQuizId)
    return
  }

  const loadedQuiz = readStorage<QuizGenerateResponse>(CURRENT_QUIZ_KEY)
  const loadedRecords = readStorage<AnswerRecord[]>(ANSWER_RECORDS_KEY)
  if (
    !loadedQuiz ||
    !Array.isArray(loadedQuiz.questions) ||
    loadedQuiz.questions.length === 0
  ) {
    errorMessage.value = '缺少题目数据，请先完成一次闯关'
    return
  }
  if (!Array.isArray(loadedRecords) || loadedRecords.length === 0) {
    errorMessage.value = '缺少答题记录，请先完成一次闯关'
    return
  }
  quizData.value = loadedQuiz
  answerRecords.value = loadedRecords
  void fetchReport()
})

async function loadServerDetail(quizId: string) {
  if (detailLoading.value) return
  detailLoading.value = true
  errorMessage.value = ''
  canRetry.value = false
  try {
    await waitForLogin()
    if (!isLoggedIn.value) {
      errorMessage.value = '未找到该次闯关记录，请返回首页重试'
      return
    }
    const detail = await getQuizDetail(quizId)
    quizData.value = {
      quiz_id: detail.quiz_id,
      title: detail.title,
      summary: detail.summary,
      questions: detail.questions,
      image_notice: null,
    }
    answerRecords.value = detail.answer_records
    report.value = detail.report
    serverUserInput.value = detail.user_input || ''
    applyServerSourceMeta(detail)
    // 服务端存在已完成记录即说明报告落库并已结算过 XP
    xpRewarded.value = true
  } catch (err) {
    errorMessage.value =
      err instanceof Error ? err.message : '加载闯关记录失败，请稍后重试'
    canRetry.value = true
  } finally {
    detailLoading.value = false
  }
}



async function fetchReport() {
  if (!quizData.value || answerRecords.value.length === 0 || loading.value) return
  loading.value = true
  errorMessage.value = ''
  canRetry.value = false
  try {
    // 等待启动时自动 mock 登录完成，让请求带上 token 走登录态落库与 XP 结算
    await waitForLogin()
    const loggedIn = isLoggedIn.value
    const data = await generateReport({
      quiz_id: quizData.value.quiz_id,
      topic: quizData.value.title,
      questions: quizData.value.questions,
      answer_records: answerRecords.value,
    })
    report.value = data
    xpRewarded.value = loggedIn
    // 回填本地历史并刷新用户 XP 缓存（游客态不结算，也不展示加经验）
    historyStore.saveLocalEntry({
      quizData: quizData.value,
      answerRecords: answerRecords.value,
      report: data,
      xpRewarded: loggedIn,
    })
    // 报告生成后服务端历史（准确率）与用户 XP/统计已更新：失效历史缓存并刷新用户资料
    historyStore.invalidate()
    if (loggedIn) void userStore.refreshUserInfo()
  } catch (err) {
    errorMessage.value =
      err instanceof Error ? err.message : '报告生成失败，请稍后重试'
    canRetry.value = true
  } finally {
    loading.value = false
  }
}

function handleRetry() {
  if (currentRouteQuizId.value && !quizData.value) {
    void loadServerDetail(currentRouteQuizId.value)
    return
  }
  void fetchReport()
}

function applyServerSourceMeta(detail: {
  source_type?: string
  doc_id?: string | null
  doc_file_name?: string | null
  use_web_search?: boolean
}) {
  serverSourceType.value = detail.source_type || ''
  serverDocId.value = detail.doc_id || ''
  serverDocFileName.value = detail.doc_file_name || ''
  serverUseWebSearch.value = Boolean(detail.use_web_search)
}

function isKnowledgeSource(
  sourceType: string | undefined,
  userInput: string,
): boolean {
  return (
    sourceType === 'knowledge' ||
    sourceType === 'knowledge_web' ||
    userInput.startsWith(KNOWLEDGE_INPUT_PREFIX)
  )
}

function buildRegenerateSettings(): QuizGenerationSettings {
  const saved = quizData.value
    ? historyStore.getLocalByQuizId(quizData.value.quiz_id)?.settings
    : undefined
  const userInput =
    saved?.userInput?.trim() ||
    serverUserInput.value.trim() ||
    quizData.value?.title ||
    ''
  const fallbackCount =
    quizData.value?.questions?.length && quizData.value.questions.length > 0
      ? quizData.value.questions.length
      : 5
  const docId = saved?.docId || serverDocId.value || undefined
  const useWebSearch = saved?.useWebSearch ?? serverUseWebSearch.value
  let sourceType = saved?.sourceType || serverSourceType.value || ''
  if (!sourceType) {
    if (docId) {
      sourceType = useWebSearch ? 'knowledge_web' : 'knowledge'
    } else {
      sourceType = isKnowledgeSource('', userInput) ? 'knowledge' : 'web'
    }
  }
  return {
    userInput,
    questionCount: saved?.questionCount || fallbackCount,
    difficulty: saved?.difficulty || 'mixed',
    docId,
    docFileName: saved?.docFileName || serverDocFileName.value || undefined,
    useWebSearch: docId ? Boolean(useWebSearch) : false,
    sourceType,
  }
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function pollQuizTask(
  taskId: string,
  runId: number,
): Promise<QuizGenerateResponse | null> {
  const startedAt = Date.now()
  let attempt = 0
  let failures = 0
  while (true) {
    if (runId !== regenRunId) return null
    if (Date.now() - startedAt >= POLL_TIMEOUT_MS) {
      throw new Error('出题超时，请稍后在「我的」查看或重试')
    }
    const waitMs =
      POLL_INTERVALS_MS[Math.min(attempt, POLL_INTERVALS_MS.length - 1)]
    attempt += 1
    await sleep(waitMs)
    if (runId !== regenRunId) return null

    let status: QuizTaskStatusResponse
    try {
      status = await getQuizTaskStatus(taskId)
      failures = 0
    } catch (err) {
      failures += 1
      if (failures >= MAX_POLL_FAILURES) {
        throw err instanceof Error
          ? err
          : new Error('查询出题任务失败，请稍后重试')
      }
      continue
    }
    if (runId !== regenRunId) return null

    if (status.status === 'completed') {
      if (!status.result) {
        throw new Error('出题任务已完成但未返回题目数据，请重试')
      }
      return status.result
    }
    if (status.status === 'failed') {
      throw new Error(status.error_message || '出题失败，请稍后重试')
    }
  }
}

async function recoverSourceMetaFromServer() {
  if (!currentRouteQuizId.value) return
  try {
    await waitForLogin()
    if (!isLoggedIn.value) return
    const detail = await getQuizDetail(currentRouteQuizId.value)
    applyServerSourceMeta(detail)
    if (!serverUserInput.value) {
      serverUserInput.value = detail.user_input || ''
    }
  } catch {
    // 拉取服务端来源元数据失败不阻断后续兜底提示
  }
}

function enterKnowledgePage() {
  uni.reLaunch({ url: '/pages/knowledge/index' })
}

function promptMissingKnowledgeDoc() {
  uni.showModal({
    title: '无法复用知识库文档',
    content:
      '这条历史记录缺少知识库文档信息（可能文档已过期删除，或记录来自旧版本），请前往「知识库」重新选择文档出题。',
    confirmText: '去知识库',
    cancelText: '取消',
    success: (res) => {
      if (res.confirm) enterKnowledgePage()
    },
  })
}

async function handleAgain() {
  // 再来一组：按原出题来源复用参数；知识库来源必须走异步接口并携带 doc_id
  if (regenerating.value) return
  let settings = buildRegenerateSettings()

  if (
    isKnowledgeSource(settings.sourceType, settings.userInput) &&
    !settings.docId
  ) {
    await recoverSourceMetaFromServer()
    settings = buildRegenerateSettings()
  }

  if (!settings.userInput) {
    uni.showToast({ title: '缺少学习主题，请返回首页重新输入', icon: 'none' })
    return
  }

  const knowledgeSource = isKnowledgeSource(
    settings.sourceType,
    settings.userInput,
  )
  if (knowledgeSource && !settings.docId) {
    promptMissingKnowledgeDoc()
    return
  }

  const runId = ++regenRunId
  regenerating.value = true
  try {
    await waitForLogin()
    if (runId !== regenRunId) return

    let nextQuiz: QuizGenerateResponse | null = null
    if (knowledgeSource && settings.docId) {
      if (!isLoggedIn.value) {
        throw new Error('使用知识库出题需要先登录')
      }
      const created = await createQuizTask(
        settings.userInput,
        settings.questionCount,
        settings.difficulty,
        {
          docId: settings.docId,
          useWebSearch: Boolean(settings.useWebSearch),
        },
      )
      if (runId !== regenRunId) return
      nextQuiz = await pollQuizTask(created.task_id, runId)
    } else {
      nextQuiz = await generateQuiz(
        settings.userInput,
        settings.questionCount,
        settings.difficulty,
      )
    }

    if (runId !== regenRunId || !nextQuiz) return
    uni.setStorageSync(CURRENT_QUIZ_KEY, JSON.stringify(nextQuiz))
    uni.setStorageSync(CURRENT_QUIZ_SETTINGS_KEY, JSON.stringify(settings))
    uni.removeStorageSync(ANSWER_RECORDS_KEY)
    // 重新生成了一组闯关：服务端历史列表已变化
    historyStore.invalidate()
    uni.reLaunch({ url: '/pages/quiz/index' })
  } catch (err) {
    if (runId !== regenRunId) return
    const message = err instanceof Error ? err.message : '生成失败，请稍后重试'
    uni.showToast({ title: message, icon: 'none', duration: 3000 })
  } finally {
    if (runId === regenRunId) {
      regenerating.value = false
    }
  }
}

function handleBackHome() {
  if (regenerating.value) return
  uni.reLaunch({ url: '/pages/index/index' })
}
</script>

<template>
  <view class="page-root report-page" :class="themeClass">
    <view
      class="page-container report-content"
      :class="{
        'with-bottom-bar':
          !detailLoading && !loading && !errorMessage && report,
      }"
    >
      <!-- 服务端历史详情加载中 -->
      <view v-if="detailLoading" class="state-card">
        <text class="state-emoji">📖</text>
        <text class="state-title">正在加载闯关记录...</text>
        <text class="state-desc">马上为你展示这次闯关的复盘报告。</text>
      </view>

      <!-- 生成中 -->
      <view v-else-if="loading" class="state-card">
        <text class="state-emoji">🧠</text>
        <text class="state-title">AI 正在生成复盘报告...</text>
        <text class="state-desc">先看结果，再看错因，最后给你下一步建议。</text>
      </view>

      <!-- 失败 / 缺少数据 -->
      <view v-else-if="errorMessage" class="state-card">
        <text class="state-title state-error">{{ errorMessage }}</text>
        <view v-if="canRetry" class="btn-primary state-btn" @click="handleRetry">
          <text>重试</text>
        </view>
        <view class="btn-secondary state-btn" @click="handleBackHome">
          <text>返回首页</text>
        </view>
      </view>

      <!-- 报告内容 -->
      <template v-else-if="report">
        <view class="topic-bar">
          <text class="topic-bar__title">{{ quizData?.title }}</text>
          <xp-pill v-if="xpRewarded" :label="`+${gainXp} XP`" :with-star="false" />
          <view v-else class="guest-pill">
            <text>{{ xpUnsettledLabel }}</text>
          </view>
        </view>

        <view class="report-title-row">
          <text class="report-title-emoji">{{ reportTitleEmoji }}</text>
          <text class="report-title">{{ reportTitle }}</text>
        </view>
        <text class="report-subtitle">先看结果，再看错因，最后给你下一步建议。</text>

        <view class="stat-row">
          <view class="stat-pill is-correct">
            <text>✓ 答对 {{ correctCount }} 题</text>
          </view>
          <view class="stat-pill is-wrong">
            <text>✗ 答错 {{ wrongCount }} 题</text>
          </view>
        </view>

        <report-section-card title="⏱ 掌握度">
          <view class="mastery">
            <accuracy-ring :value="displayAccuracy" />
            <view class="mastery__detail">
              <text class="mastery__text">{{ masteryText }}</text>
              <view class="mastery__bar">
                <view
                  class="mastery__fill"
                  :style="{ width: `${displayAccuracy}%` }"
                />
              </view>
            </view>
          </view>
        </report-section-card>

        <report-section-card :title="`⚠️ 最该补的 ${report.weak_points.length} 点`">
          <text v-if="report.weak_points.length === 0" class="body-text">
            暂无薄弱知识点，继续保持～
          </text>
          <text
            v-for="(point, index) in report.weak_points"
            :key="`weak-${index}`"
            class="list-item"
          >
            {{ index + 1 }}. {{ point }}
          </text>
        </report-section-card>

        <report-section-card title="📝 知识总结">
          <text
            v-for="(line, index) in report.three_line_summary"
            :key="`summary-${index}`"
            class="paragraph"
          >
            {{ line }}
          </text>
        </report-section-card>

        <report-section-card title="💡 建议">
          <text v-if="report.advice.length === 0" class="body-text">暂无建议</text>
          <view
            v-for="(item, index) in report.advice"
            :key="`advice-${index}`"
            class="advice-item"
          >
            <text class="advice-dot">•</text>
            <text class="advice-text">{{ item }}</text>
          </view>
        </report-section-card>

        <report-section-card title="✨ 分享金句">
          <text class="quote-text">{{ report.share_quote }}</text>
        </report-section-card>

        <report-section-card title="📖 题目回顾">
          <view
            v-for="item in reviewItems"
            :key="item.id"
            class="review-item"
          >
            <text class="review-stem">{{ item.order }}. {{ item.stem }}</text>
            <text
              class="review-result"
              :class="item.isCorrect ? 'is-correct' : 'is-wrong'"
            >
              {{ item.isCorrect ? '✓ 答对了' : '✗ 答错了' }}
            </text>
            <text class="review-explain">{{ item.explanation }}</text>
          </view>
        </report-section-card>
      </template>
    </view>

    <!-- 底部固定操作 -->
    <view
      v-if="!loading && !errorMessage && report"
      class="bottom-bar"
    >
      <view
        class="btn-primary bottom-btn"
        :class="{ 'is-disabled': regenerating }"
        @click="handleAgain"
      >
        <text>{{ regenerating ? 'AI 正在生成题目...' : '再来一组' }}</text>
      </view>
      <view
        class="btn-secondary bottom-btn"
        :class="{ 'is-disabled': regenerating }"
        @click="handleBackHome"
      >
        <text>返回首页</text>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.report-page {
  min-height: 100vh;
}

.report-content.with-bottom-bar {
  padding-bottom: calc(180rpx + env(safe-area-inset-bottom));
}

.state-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 88rpx 32rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.state-emoji {
  font-size: 72rpx;
  margin-bottom: 20rpx;
}

.state-title {
  font-size: 32rpx;
  font-weight: 700;
  color: var(--color-text);
  text-align: center;
  line-height: 1.5;
}

.state-error {
  color: var(--color-danger-text);
}

.state-desc {
  margin-top: 14rpx;
  font-size: 26rpx;
  line-height: 1.6;
  color: var(--color-text-secondary);
  text-align: center;
}

.state-btn {
  width: 100%;
  margin-top: 24rpx;
}

.topic-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 20rpx 24rpx;
  margin-bottom: 28rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.topic-bar__title {
  flex: 1;
  margin-right: 16rpx;
  font-size: 28rpx;
  font-weight: 600;
  color: var(--color-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.report-title-row {
  display: flex;
  align-items: center;
  margin-bottom: 12rpx;
}

.report-title-emoji {
  margin-right: 12rpx;
  font-size: 46rpx;
  line-height: 1;
}

.report-title {
  font-size: 48rpx;
  font-weight: 800;
  line-height: 1.3;
  color: var(--color-text);
}

.report-subtitle {
  display: block;
  margin-bottom: 22rpx;
  font-size: 26rpx;
  line-height: 1.5;
  color: var(--color-text-secondary);
}

.stat-row {
  display: flex;
  flex-wrap: wrap;
  margin-bottom: 20rpx;
}

.stat-pill {
  padding: 10rpx 22rpx;
  margin: 0 16rpx 12rpx 0;
  border-radius: var(--radius-pill);
  font-size: 24rpx;
  font-weight: 600;
}

.stat-pill.is-correct {
  background-color: var(--color-success-soft);
  border: 2rpx solid var(--color-success-border);
  color: var(--color-success-text);
}

.stat-pill.is-wrong {
  background-color: var(--color-danger-soft);
  border: 2rpx solid var(--color-danger-border);
  color: var(--color-danger-text);
}

.mastery {
  display: flex;
  align-items: center;
}

.mastery__detail {
  flex: 1;
  margin-left: 24rpx;
}

.mastery__text {
  display: block;
  font-size: 27rpx;
  line-height: 1.65;
  color: var(--color-text-secondary);
}

.mastery__bar {
  height: 14rpx;
  margin-top: 18rpx;
  border-radius: var(--radius-pill);
  background-color: var(--color-ring-track);
  overflow: hidden;
}

.mastery__fill {
  height: 100%;
  border-radius: var(--radius-pill);
  background: var(--color-primary-gradient);
  transition: width 0.3s ease;
}

.body-text {
  font-size: 27rpx;
  line-height: 1.7;
  color: var(--color-text-secondary);
}

.list-item {
  display: block;
  font-size: 27rpx;
  line-height: 1.85;
  color: var(--color-text);
}

.paragraph {
  display: block;
  margin-bottom: 16rpx;
  font-size: 27rpx;
  line-height: 1.7;
  color: var(--color-text-secondary);
}

.paragraph:last-child {
  margin-bottom: 0;
}

.advice-item {
  display: flex;
  align-items: flex-start;
  margin-bottom: 12rpx;
}

.advice-item:last-child {
  margin-bottom: 0;
}

.advice-dot {
  width: 24rpx;
  color: var(--color-primary);
  font-weight: 700;
  line-height: 1.65;
}

.advice-text {
  flex: 1;
  font-size: 27rpx;
  line-height: 1.65;
  color: var(--color-text);
}

.quote-text {
  font-size: 30rpx;
  font-weight: 700;
  line-height: 1.7;
  color: var(--color-primary);
}

.review-item {
  padding: 22rpx;
  margin-bottom: 18rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
}

.review-item:last-child {
  margin-bottom: 0;
}

.review-stem {
  display: block;
  margin-bottom: 10rpx;
  font-size: 27rpx;
  font-weight: 600;
  line-height: 1.55;
  color: var(--color-text);
}

.review-result {
  display: block;
  margin-bottom: 10rpx;
  font-size: 24rpx;
  font-weight: 600;
}

.review-result.is-correct {
  color: var(--color-success-text);
}

.review-result.is-wrong {
  color: var(--color-danger-text);
}

.review-explain {
  display: block;
  font-size: 25rpx;
  line-height: 1.7;
  color: var(--color-text-secondary);
}

.bottom-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 30;
  display: flex;
  gap: 20rpx;
  padding: 16rpx 32rpx;
  padding-bottom: calc(16rpx + constant(safe-area-inset-bottom));
  padding-bottom: calc(16rpx + env(safe-area-inset-bottom));
  background-color: var(--color-bg);
  border-top: 2rpx solid var(--color-border);
}

.bottom-btn {
  flex: 1;
}

.bottom-btn.is-disabled {
  opacity: 0.6;
}
</style>
