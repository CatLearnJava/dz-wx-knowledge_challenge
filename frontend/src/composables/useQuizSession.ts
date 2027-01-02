import { computed, ref } from 'vue'
import type {
  AnswerRecord,
  Question,
  QuizGenerateResponse,
} from '../services/modules/quiz'
import {
  useHistoryStore,
  type QuizGenerationSettings,
} from '../stores/history'

// 闯关页：读取当前题目、逐题作答与提交、本地答题记录/历史写入、前后翻题
const CURRENT_QUIZ_KEY = 'currentQuizData'
const ANSWER_RECORDS_KEY = 'currentAnswerRecords'
const CURRENT_QUIZ_SETTINGS_KEY = 'currentQuizSettings'

export function useQuizSession() {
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
  const isCurrentCorrect = computed(
    () => currentRecord.value?.is_correct ?? false,
  )
  const correctCount = computed(
    () =>
      Object.values(records.value).filter((record) => record.is_correct).length,
  )

  function syncQuestionState(index: number) {
    const existing = records.value[index]
    if (existing) {
      selectedAnswers.value = [...existing.selected_answers]
    } else {
      selectedAnswers.value = []
      startTime.value = Date.now()
    }
  }

  function loadQuiz(options?: Record<string, string | undefined>) {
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
        parsed = JSON.parse(
          decodeURIComponent(options.quizData),
        ) as QuizGenerateResponse
      }
    } catch {
      parsed = null
    }

    if (
      !parsed ||
      !Array.isArray(parsed.questions) ||
      parsed.questions.length === 0
    ) {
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
    if (submitted.value || !question || selectedAnswers.value.length === 0)
      return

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

  // 未完成全部题目就退出时：放弃本次闯关并清理当前轮次缓存（不写历史、不生成报告、不结算 XP）
  function cleanupOnUnload() {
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
  }

  return {
    quizData,
    currentQuestion,
    totalQuestions,
    currentIndex,
    selectedAnswers,
    submitted,
    isCurrentCorrect,
    correctCount,
    loadQuiz,
    cleanupOnUnload,
    handleOptionClick,
    handleSubmit,
    handleNext,
    handlePrev,
    handleBackHome,
  }
}
