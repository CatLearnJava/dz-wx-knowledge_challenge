<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow, onUnload } from '@dcloudio/uni-app'
import type {
  AnswerRecord,
  Question,
  QuizGenerateResponse,
} from '../../services/modules/quiz'
import { isLoggedIn } from '../../services/api'
import { useHistoryStore, type QuizGenerationSettings } from '../../stores/history'
import { useTheme } from '../../composables/useTheme'
import { storeToRefs } from 'pinia'
import { useUserStore } from '../../stores/user'
import AnswerFeedback from '../../components/answer-feedback/answer-feedback.vue'
import OptionCard, {
  type OptionState,
} from '../../components/option-card/option-card.vue'
import QuizProgress from '../../components/quiz-progress/quiz-progress.vue'
import XpPill from '../../components/xp-pill/xp-pill.vue'

// 闯关页：逐题作答并产出完整 answer_records；最后一题确认答案后“查看报告 →”直达报告页
const CURRENT_QUIZ_KEY = 'currentQuizData'
const ANSWER_RECORDS_KEY = 'currentAnswerRecords'
const CURRENT_QUIZ_SETTINGS_KEY = 'currentQuizSettings'

const { themeClass, applyNativeTheme } = useTheme()
const userStore = useUserStore()
const { userInfo } = storeToRefs(userStore)
const historyStore = useHistoryStore()

const quizData = ref<QuizGenerateResponse | null>(null)
let quizSettings: QuizGenerationSettings | undefined
const currentIndex = ref(0)
const selectedAnswers = ref<string[]>([])
const startTime = ref(Date.now())
// 以题目下标为 key 保存已提交答案，回看时只读
const records = ref<Record<number, AnswerRecord>>({})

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

onShow(() => {
  applyNativeTheme()
})

// 未完成全部题目就退出时：放弃本次闯关并清理当前轮次缓存（不写历史、不生成报告、不结算 XP）
onUnload(() => {
  const answeredCount = Object.keys(records.value).length
  const completed =
    Boolean(quizData.value) &&
    totalQuestions.value > 0 &&
    answeredCount >= totalQuestions.value
  if (!completed) {
    uni.removeStorageSync(CURRENT_QUIZ_KEY)
    uni.removeStorageSync(ANSWER_RECORDS_KEY)
    uni.removeStorageSync(CURRENT_QUIZ_SETTINGS_KEY)
  }
})

onLoad((options) => {
  let parsed: QuizGenerateResponse | null = null
  try {
    const rawSettings = uni.getStorageSync(CURRENT_QUIZ_SETTINGS_KEY)
    if (typeof rawSettings === 'string' && rawSettings) {
      quizSettings = JSON.parse(rawSettings) as QuizGenerationSettings
    } else if (rawSettings && typeof rawSettings === 'object') {
      quizSettings = rawSettings as QuizGenerationSettings
    }
  } catch {
    quizSettings = undefined
  }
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

  // 全部题目答完时先写入本地闯关历史（报告生成后回填 report，首页/我的页即可统计与回看）
  if (quizData.value && orderedRecords.length === questions.value.length) {
    historyStore.saveLocalEntry({
      quizData: quizData.value,
      answerRecords: orderedRecords,
      settings: quizSettings,
    })
  }
}

function handleNext() {
  if (!submitted.value) return
  if (currentIndex.value < totalQuestions.value - 1) {
    currentIndex.value += 1
    syncQuestionState(currentIndex.value)
  } else {
    // 最后一题直接进入报告页，不再经过中间完成页
    uni.navigateTo({ url: '/pages/report/index' })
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

function getOptionState(key: string): OptionState {
  if (!currentQuestion.value) return 'default'
  if (!submitted.value) {
    return selectedAnswers.value.includes(key) ? 'selected' : 'default'
  }
  const isCorrectAnswer = currentQuestion.value.answer.includes(key)
  const isSelected = selectedAnswers.value.includes(key)
  if (isCorrectAnswer) return 'correct'
  if (isSelected) return 'wrong'
  return 'default'
}

</script>

<template>
  <view class="page-root quiz-page" :class="themeClass">
    <!-- 加载失败兜底 -->
    <view v-if="!quizData || !currentQuestion" class="empty-block">
      <text class="empty-text">题目加载失败</text>
      <view class="btn-primary empty-btn" @click="handleBackHome">
        <text>返回首页</text>
      </view>
    </view>

    <!-- 答题中 -->
    <template v-else>
      <quiz-progress
        :current="currentIndex + 1"
        :total="totalQuestions"
        :correct="correctCount"
      >
        <template #right>
          <xp-pill v-if="isLoggedIn" :label="userInfo.total_xp" />
          <view v-else class="guest-pill">
            <text>游客模式</text>
          </view>
        </template>
      </quiz-progress>

      <text class="quiz-stem">{{ currentQuestion.stem }}</text>

      <view class="options-list">
        <option-card
          v-for="opt in currentQuestion.options"
          :key="opt.key"
          :option-key="opt.key"
          :text="opt.text"
          :state="getOptionState(opt.key)"
          @select="handleOptionClick"
        />
      </view>

      <!-- 未提交：确认答案 -->
      <view
        v-if="!submitted && selectedAnswers.length > 0"
        class="btn-outline-primary submit-btn"
        @click="handleSubmit"
      >
        <text>确认答案</text>
      </view>

      <!-- 已提交：结果、解析与翻页 -->
      <template v-if="submitted">
        <answer-feedback
          :correct="isCurrentCorrect"
          :explanation="currentQuestion.explanation"
          :show-xp="isLoggedIn"
        />

        <view class="action-row">
          <view
            v-if="currentIndex > 0"
            class="btn-secondary action-btn"
            @click="handlePrev"
          >
            <text>上一题</text>
          </view>
          <view class="btn-outline-primary action-btn" @click="handleNext">
            <text>{{ currentIndex < totalQuestions - 1 ? '继续 →' : '查看报告 →' }}</text>
          </view>
        </view>
      </template>

      <!-- 未提交但可回看上一题 -->
      <view v-else-if="currentIndex > 0" class="action-row">
        <view class="btn-secondary action-btn" @click="handlePrev">
          <text>上一题</text>
        </view>
      </view>
    </template>
  </view>
</template>

<style lang="scss" scoped>
.quiz-page {
  min-height: 100vh;
  padding: 24rpx 32rpx 64rpx;
  box-sizing: border-box;
}

.quiz-stem {
  display: block;
  margin-bottom: 28rpx;
  font-size: 38rpx;
  font-weight: 700;
  line-height: 1.55;
  color: var(--color-text);
}

.options-list {
  display: flex;
  flex-direction: column;
  gap: 20rpx;
}

.submit-btn {
  margin-top: 28rpx;
}

.action-row {
  display: flex;
  align-items: center;
  gap: 20rpx;
  margin-top: 28rpx;
}

.action-btn {
  flex: 1;
}

.empty-btn {
  width: 320rpx;
  margin-top: 32rpx;
}
</style>
