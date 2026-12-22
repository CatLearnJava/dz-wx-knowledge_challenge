<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { waitForLogin } from '../../services/modules/auth'
import type { AnswerRecord, QuizGenerateResponse } from '../../services/modules/quiz'
import {
  generateReport,
  type ReportGenerateResponse,
} from '../../services/modules/report'

// 极简报告页（验证 T08 报告接口用）：读取闯关页保存的题目与答题记录，调用 /report/generate 并按字段渲染
const CURRENT_QUIZ_KEY = 'currentQuizData'
const ANSWER_RECORDS_KEY = 'currentAnswerRecords'

const loading = ref(false)
const errorMessage = ref('')
const report = ref<ReportGenerateResponse | null>(null)
const quizData = ref<QuizGenerateResponse | null>(null)
const answerRecords = ref<AnswerRecord[]>([])

// 保存本次请求上下文，失败后可重试；“重新生成”也复用同一份数据（可验证重复提交静默语义）
let pendingRequest: {
  quizId: string
  topic: string
  questions: QuizGenerateResponse['questions']
  answerRecords: AnswerRecord[]
} | null = null

const totalCount = computed(() => answerRecords.value.length)
const correctCount = computed(
  () => answerRecords.value.filter((record) => record.is_correct).length,
)
const localAccuracy = computed(() =>
  totalCount.value > 0
    ? Math.round((correctCount.value / totalCount.value) * 100)
    : 0,
)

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

onLoad(() => {
  const quiz = readStorage<QuizGenerateResponse>(CURRENT_QUIZ_KEY)
  const records = readStorage<AnswerRecord[]>(ANSWER_RECORDS_KEY)

  if (!quiz || !Array.isArray(quiz.questions) || quiz.questions.length === 0) {
    errorMessage.value = '缺少题目数据，请先完成一次闯关'
    return
  }
  if (!Array.isArray(records) || records.length === 0) {
    errorMessage.value = '缺少答题记录，请先完成一次闯关'
    return
  }

  quizData.value = quiz
  answerRecords.value = records
  pendingRequest = {
    quizId: quiz.quiz_id,
    topic: quiz.title,
    questions: quiz.questions,
    answerRecords: records,
  }
  void fetchReport()
})

async function fetchReport() {
  if (!pendingRequest || loading.value) return
  loading.value = true
  errorMessage.value = ''
  try {
    // 等待启动时自动 mock 登录完成，让请求带上 token 走登录态落库与 XP 结算
    await waitForLogin()
    report.value = await generateReport({
      quiz_id: pendingRequest.quizId,
      topic: pendingRequest.topic,
      questions: pendingRequest.questions,
      answer_records: pendingRequest.answerRecords,
    })
  } catch (err) {
    report.value = null
    errorMessage.value = err instanceof Error ? err.message : '报告生成失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

function handleRetry() {
  void fetchReport()
}

function handleBackHome() {
  uni.reLaunch({ url: '/pages/index/index' })
}
</script>

<template>
  <view class="report-page">
    <view v-if="quizData" class="quiz-summary">
      <text class="quiz-title">{{ quizData.title }}</text>
      <text class="quiz-meta">
        答对 {{ correctCount }} / {{ totalCount }} 题 · 本地正确率 {{ localAccuracy }}%
      </text>
    </view>

    <!-- 生成中 -->
    <view v-if="loading" class="state-card">
      <text class="state-title">AI 正在生成复盘报告...</text>
      <text class="state-desc">通常需要几秒钟，请稍候</text>
    </view>

    <!-- 失败态（含缺少数据 / 接口报错） -->
    <view v-else-if="errorMessage" class="state-card">
      <text class="state-title state-error">{{ errorMessage }}</text>
      <view v-if="pendingRequest" class="btn-primary state-btn" @click="handleRetry">
        <text>重新生成</text>
      </view>
      <view class="btn-secondary state-btn" @click="handleBackHome">
        <text>返回首页</text>
      </view>
    </view>

    <!-- 报告结果：按字段纯文本渲染 -->
    <template v-else-if="report">
      <view class="success-badge">
        <text>报告生成成功</text>
      </view>

      <view class="card">
        <text class="card-title">掌握度</text>
        <text class="accuracy-value">{{ report.accuracy }}%</text>
      </view>

      <view class="card">
        <text class="card-title">掌握较好的知识点</text>
        <text v-if="report.mastered_points.length === 0" class="empty-line">
          暂无
        </text>
        <text
          v-for="(point, index) in report.mastered_points"
          :key="`mastered-${index}`"
          class="line-item"
        >
          {{ index + 1 }}. {{ point }}
        </text>
      </view>

      <view class="card">
        <text class="card-title">薄弱知识点</text>
        <text v-if="report.weak_points.length === 0" class="empty-line">暂无</text>
        <text
          v-for="(point, index) in report.weak_points"
          :key="`weak-${index}`"
          class="line-item"
        >
          {{ index + 1 }}. {{ point }}
        </text>
      </view>

      <view class="card">
        <text class="card-title">知识总结</text>
        <text
          v-for="(line, index) in report.three_line_summary"
          :key="`summary-${index}`"
          class="line-item"
        >
          {{ line }}
        </text>
      </view>

      <view class="card">
        <text class="card-title">建议</text>
        <text v-if="report.advice.length === 0" class="empty-line">暂无</text>
        <text
          v-for="(item, index) in report.advice"
          :key="`advice-${index}`"
          class="line-item"
        >
          {{ item }}
        </text>
      </view>

      <view class="card">
        <text class="card-title">分享金句</text>
        <text class="quote-text">{{ report.share_quote }}</text>
      </view>

      <view class="action-row">
        <view class="btn-primary action-btn" @click="handleRetry">
          <text>重新生成</text>
        </view>
        <view class="btn-secondary action-btn" @click="handleBackHome">
          <text>返回首页</text>
        </view>
      </view>
    </template>
  </view>
</template>

<style lang="scss" scoped>
.report-page {
  min-height: 100vh;
  padding: 32rpx 32rpx 64rpx;
  box-sizing: border-box;
}

.quiz-summary {
  display: flex;
  flex-direction: column;
  margin-bottom: 24rpx;
}

.quiz-title {
  font-size: 36rpx;
  font-weight: 700;
  color: #2b2118;
  margin-bottom: 8rpx;
}

.quiz-meta {
  font-size: 26rpx;
  color: #8a7a6b;
}

.state-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 64rpx 32rpx;
  background-color: #fffbf8;
  border-radius: 24rpx;
  box-shadow: 0 8rpx 24rpx rgba(95, 62, 28, 0.06);
}

.state-title {
  font-size: 30rpx;
  color: #2b2118;
  margin-bottom: 12rpx;
}

.state-error {
  color: #d64545;
  text-align: center;
  line-height: 1.5;
}

.state-desc {
  font-size: 24rpx;
  color: #a49380;
}

.state-btn {
  width: 100%;
  margin-top: 24rpx;
}

.success-badge {
  display: inline-flex;
  padding: 8rpx 24rpx;
  margin-bottom: 20rpx;
  border-radius: 999rpx;
  background-color: #eef8f1;
  color: #3f9c5a;
  font-size: 24rpx;
}

.card {
  display: flex;
  flex-direction: column;
  padding: 28rpx;
  margin-bottom: 20rpx;
  background-color: #fffbf8;
  border-radius: 20rpx;
  box-shadow: 0 8rpx 24rpx rgba(95, 62, 28, 0.06);
}

.card-title {
  font-size: 28rpx;
  font-weight: 600;
  color: #6b5a48;
  margin-bottom: 16rpx;
}

.accuracy-value {
  font-size: 64rpx;
  font-weight: 700;
  color: #df5f1f;
}

.line-item {
  display: block;
  font-size: 28rpx;
  line-height: 1.7;
  color: #2b2118;
}

.empty-line {
  font-size: 26rpx;
  color: #a49380;
}

.quote-text {
  font-size: 30rpx;
  line-height: 1.6;
  color: #2b2118;
  font-weight: 600;
}

.action-row {
  display: flex;
  gap: 20rpx;
  margin-top: 12rpx;
}

.action-btn {
  flex: 1;
}

.btn-primary,
.btn-secondary {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 88rpx;
  border-radius: 999rpx;
  font-size: 30rpx;
  font-weight: 600;
}

.btn-primary {
  background: linear-gradient(135deg, #f08a3c, #df5f1f);
  color: #ffffff;
}

.btn-secondary {
  background-color: #fffbf8;
  border: 2rpx solid #eadfd2;
  color: #6b5a48;
  box-sizing: border-box;
}
</style>
