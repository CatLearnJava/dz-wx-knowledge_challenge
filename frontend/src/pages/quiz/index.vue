<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import type {
  AnswerRecord,
  Question,
  QuizGenerateResponse,
} from '../../services/modules/quiz'

// 闯关页：解析入口页传入的题目（本地存储或路由参数），逐题作答并产出完整 answer_records
const CURRENT_QUIZ_KEY = 'currentQuizData'
// 答题记录本地存储键：每提交一题同步写入，便于在 DevTools 查看并供 T08 报告接口使用
const ANSWER_RECORDS_KEY = 'currentAnswerRecords'

const quizData = ref<QuizGenerateResponse | null>(null)
const currentIndex = ref(0)
const selectedAnswers = ref<string[]>([])
const startTime = ref(Date.now())
// 以题目下标为 key 保存已提交答案，回看时只读
const records = ref<Record<number, AnswerRecord>>({})
const finished = ref(false)

const questions = computed<Question[]>(() => quizData.value?.questions ?? [])
const totalQuestions = computed(() => questions.value.length)
const currentQuestion = computed<Question | undefined>(
  () => questions.value[currentIndex.value],
)
const currentRecord = computed<AnswerRecord | undefined>(
  () => records.value[currentIndex.value],
)
const submitted = computed(() => Boolean(currentRecord.value))
const isCurrentCorrect = computed(() => currentRecord.value?.is_correct ?? false)
const correctCount = computed(
  () => Object.values(records.value).filter((record) => record.is_correct).length,
)
const progressPercent = computed(() =>
  totalQuestions.value > 0 ? ((currentIndex.value + 1) / totalQuestions.value) * 100 : 0,
)
const completedAnswerRecords = computed<AnswerRecord[]>(() =>
  questions.value
    .map((_, index) => records.value[index])
    .filter((record): record is AnswerRecord => Boolean(record)),
)

onLoad((options) => {
  let parsed: QuizGenerateResponse | null = null
  try {
    const cached = uni.getStorageSync(CURRENT_QUIZ_KEY)
    if (typeof cached === 'string' && cached) {
      parsed = JSON.parse(cached) as QuizGenerateResponse
    } else if (cached && typeof cached === 'object') {
      parsed = cached as QuizGenerateResponse
    }
    // 兼容直接携带路由参数进入（与原始项目传参方式一致）
    if (!parsed && options?.quizData) {
      parsed = JSON.parse(decodeURIComponent(options.quizData)) as QuizGenerateResponse
    }
  } catch {
    parsed = null
  }

  if (!parsed || !Array.isArray(parsed.questions) || parsed.questions.length === 0) {
    quizData.value = null
    return
  }

  quizData.value = parsed
  // 新一轮闯关先清空旧记录，避免残留上一次的答题数据
  uni.removeStorageSync(ANSWER_RECORDS_KEY)
  if (parsed.title) {
    uni.setNavigationBarTitle({ title: parsed.title.slice(0, 10) })
  }
  syncQuestionState(0)
})

function syncQuestionState(index: number) {
  const existing = records.value[index]
  if (existing) {
    selectedAnswers.value = [...existing.selected_answers]
  } else {
    selectedAnswers.value = []
    startTime.value = Date.now()
  }
}

function handleOptionClick(key: string) {
  if (submitted.value || !currentQuestion.value) return
  if (currentQuestion.value.type === 'multiple') {
    selectedAnswers.value = selectedAnswers.value.includes(key)
      ? selectedAnswers.value.filter((item) => item !== key)
      : [...selectedAnswers.value, key]
  } else {
    selectedAnswers.value = [key]
  }
}

function handleSubmit() {
  const question = currentQuestion.value
  if (submitted.value || !question || selectedAnswers.value.length === 0) return

  const isCorrect =
    question.answer.length === selectedAnswers.value.length &&
    question.answer.every((key) => selectedAnswers.value.includes(key))

  const record: AnswerRecord = {
    question_id: question.id,
    selected_answers: [...selectedAnswers.value],
    is_correct: isCorrect,
    duration_ms: Math.max(0, Date.now() - startTime.value),
  }
  const nextRecords = { ...records.value, [currentIndex.value]: record }
  records.value = nextRecords
  // 每提交一题同步落本地存储，按题目顺序输出完整 AnswerRecord 数组
  const orderedRecords = questions.value
    .map((_, index) => nextRecords[index])
    .filter((item): item is AnswerRecord => Boolean(item))
  uni.setStorageSync(ANSWER_RECORDS_KEY, JSON.stringify(orderedRecords))
}

function handleNext() {
  if (!submitted.value) return
  if (currentIndex.value < totalQuestions.value - 1) {
    currentIndex.value += 1
    syncQuestionState(currentIndex.value)
  } else {
    finished.value = true
    uni.setNavigationBarTitle({ title: '闯关完成' })
  }
}

function handlePrev() {
  if (currentIndex.value <= 0) return
  currentIndex.value -= 1
  syncQuestionState(currentIndex.value)
}

function handleBackHome() {
  uni.reLaunch({ url: '/pages/index/index' })
}

function handleGoReport() {
  uni.navigateTo({ url: '/pages/report/index' })
}

function getOptionClass(key: string): string {
  if (!submitted.value || !currentQuestion.value) {
    return selectedAnswers.value.includes(key) ? 'selected' : ''
  }
  const isCorrectAnswer = currentQuestion.value.answer.includes(key)
  const isSelected = selectedAnswers.value.includes(key)
  if (isCorrectAnswer) return 'correct'
  if (isSelected) return 'wrong'
  return ''
}
</script>

<template>
  <view class="quiz-page">
    <!-- 加载失败兜底 -->
    <view v-if="!quizData || !currentQuestion" class="empty-state">
      <text class="empty-text">题目加载失败</text>
      <view class="btn-primary empty-btn" @click="handleBackHome">
        <text>返回首页</text>
      </view>
    </view>

    <!-- 闯关完成 -->
    <view v-else-if="finished" class="finish-card">
      <text class="finish-title">闯关完成</text>
      <text class="finish-score">答对 {{ correctCount }} / {{ totalQuestions }} 题</text>
      <text class="finish-desc">
        本次共记录 {{ completedAnswerRecords.length }} 条答题数据，已保存到本地；可生成 AI 复盘报告查看成绩、薄弱知识点与学习建议。
      </text>
      <view class="btn-primary finish-btn" @click="handleGoReport">
        <text>生成复盘报告</text>
      </view>
      <view class="btn-secondary finish-btn" @click="handleBackHome">
        <text>返回首页</text>
      </view>
    </view>

    <!-- 答题中 -->
    <template v-else>
      <view class="quiz-header">
        <text class="question-num">第 {{ currentIndex + 1 }} / {{ totalQuestions }} 题</text>
        <view class="correct-badge">
          <text>答对 {{ correctCount }} 题</text>
        </view>
      </view>

      <view class="progress-track">
        <view class="progress-fill" :style="{ width: `${progressPercent}%` }" />
      </view>

      <text class="quiz-title">{{ currentQuestion.stem }}</text>

      <view v-if="currentQuestion.image_url" class="question-image-wrap">
        <image class="question-image" :src="currentQuestion.image_url" mode="aspectFit" />
      </view>

      <view class="options-list">
        <view
          v-for="opt in currentQuestion.options"
          :key="opt.key"
          class="option"
          :class="getOptionClass(opt.key)"
          @click="handleOptionClick(opt.key)"
        >
          <text v-if="submitted && currentQuestion.answer.includes(opt.key)" class="mark">
            ✓
          </text>
          <text
            v-else-if="submitted && selectedAnswers.includes(opt.key)"
            class="mark mark-wrong"
          >
            ✗
          </text>
          <text class="option-text">{{ opt.key }}. {{ opt.text }}</text>
        </view>
      </view>

      <!-- 未提交：确认答案 -->
      <view
        v-if="!submitted && selectedAnswers.length > 0"
        class="btn-primary submit-btn"
        @click="handleSubmit"
      >
        <text>确认答案</text>
      </view>

      <!-- 已提交：结果、解析与翻页 -->
      <template v-if="submitted">
        <view class="result-tip" :class="isCurrentCorrect ? 'is-correct' : 'is-wrong'">
          <text class="result-label">{{ isCurrentCorrect ? '✓ 答对啦' : '✗ 答错了' }}</text>
          <text v-if="!isCurrentCorrect" class="result-answer">
            正确答案：{{ currentQuestion.answer.join('、') }}
          </text>
        </view>

        <view class="explain-box">
          <text class="explain-title">解析 · {{ currentQuestion.knowledge_point }}</text>
          <text class="explain-content">{{ currentQuestion.explanation }}</text>
        </view>

        <view class="action-row">
          <view v-if="currentIndex > 0" class="btn-secondary" @click="handlePrev">
            <text>上一题</text>
          </view>
          <view class="btn-primary next-btn" @click="handleNext">
            <text>{{ currentIndex < totalQuestions - 1 ? '下一题' : '完成闯关' }}</text>
          </view>
        </view>
      </template>

      <!-- 未提交但可回看上一题 -->
      <view v-else-if="currentIndex > 0" class="action-row">
        <view class="btn-secondary" @click="handlePrev">
          <text>上一题</text>
        </view>
      </view>
    </template>
  </view>
</template>

<style lang="scss" scoped>
.quiz-page {
  min-height: 100vh;
  padding: 32rpx 32rpx 64rpx;
  box-sizing: border-box;
}

.quiz-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20rpx;
}

.question-num {
  font-size: 28rpx;
  color: #6b5a48;
}

.correct-badge {
  padding: 8rpx 20rpx;
  border-radius: 999rpx;
  background-color: #fff3e6;
  color: #df5f1f;
  font-size: 24rpx;
}

.progress-track {
  height: 12rpx;
  border-radius: 999rpx;
  background-color: #eadfd2;
  overflow: hidden;
  margin-bottom: 36rpx;
}

.progress-fill {
  height: 100%;
  border-radius: 999rpx;
  background: linear-gradient(135deg, #f08a3c, #df5f1f);
  transition: width 0.2s ease;
}

.quiz-title {
  display: block;
  font-size: 36rpx;
  font-weight: 600;
  line-height: 1.6;
  color: #2b2118;
  margin-bottom: 28rpx;
}

.question-image-wrap {
  margin-bottom: 28rpx;
}

.question-image {
  width: 100%;
  height: 320rpx;
  border-radius: 16rpx;
}

.options-list {
  display: flex;
  flex-direction: column;
  gap: 20rpx;
}

.option {
  display: flex;
  align-items: center;
  min-height: 88rpx;
  padding: 20rpx 24rpx;
  box-sizing: border-box;
  border-radius: 16rpx;
  border: 2rpx solid #eadfd2;
  background-color: #fffbf8;
  font-size: 28rpx;
  line-height: 1.5;
  color: #2b2118;
}

.option.selected {
  border-color: #df5f1f;
  background-color: #fff3e6;
}

.option.correct {
  border-color: #3f9c5a;
  background-color: #eef8f1;
}

.option.wrong {
  border-color: #d64545;
  background-color: #fdeeee;
}

.mark {
  margin-right: 12rpx;
  color: #3f9c5a;
  font-weight: 700;
}

.mark-wrong {
  color: #d64545;
}

.option-text {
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
}

.submit-btn {
  margin-top: 36rpx;
}

.result-tip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 32rpx;
  padding: 20rpx 24rpx;
  border-radius: 16rpx;
  font-size: 28rpx;
}

.result-tip.is-correct {
  background-color: #eef8f1;
  color: #2f7d47;
}

.result-tip.is-wrong {
  background-color: #fdeeee;
  color: #b93a3a;
}

.result-label {
  font-weight: 600;
}

.result-answer {
  font-size: 24rpx;
}

.explain-box {
  margin-top: 24rpx;
  padding: 24rpx;
  border-radius: 16rpx;
  background-color: #fffbf8;
  border: 2rpx solid #eadfd2;
}

.explain-title {
  display: block;
  font-size: 26rpx;
  font-weight: 600;
  color: #df5f1f;
  margin-bottom: 12rpx;
}

.explain-content {
  font-size: 28rpx;
  line-height: 1.7;
  color: #4a3c2f;
}

.action-row {
  display: flex;
  align-items: center;
  gap: 20rpx;
  margin-top: 32rpx;
}

.action-row .btn-secondary,
.action-row .btn-primary {
  flex: 1;
}

.empty-state,
.finish-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 120rpx 32rpx;
  text-align: center;
}

.empty-text {
  font-size: 32rpx;
  color: #6b5a48;
  margin-bottom: 40rpx;
}

.empty-btn,
.finish-btn {
  width: 360rpx;
}

.finish-card .btn-secondary.finish-btn {
  margin-top: 20rpx;
}

.finish-title {
  font-size: 44rpx;
  font-weight: 700;
  color: #2b2118;
  margin-bottom: 24rpx;
}

.finish-score {
  font-size: 36rpx;
  font-weight: 600;
  color: #df5f1f;
  margin-bottom: 20rpx;
}

.finish-desc {
  font-size: 26rpx;
  line-height: 1.6;
  color: #8a7a6b;
  margin-bottom: 48rpx;
}
</style>
