<script setup lang="ts">
import { ref } from 'vue'
import { waitForLogin } from '../../services/modules/auth'
import {
  generateQuiz,
  type Difficulty,
  type QuizGenerateResponse,
} from '../../services/modules/quiz'

// 极简临时入口页：只负责输入学习内容、触发出题并跳转闯关页（T09 升级为正式首页）
const CURRENT_QUIZ_KEY = 'currentQuizData'
const ANSWER_RECORDS_KEY = 'currentAnswerRecords'

const inputValue = ref('')
const loading = ref(false)

const questionCountOptions = [3, 4, 5, 6, 7, 8, 9, 10]
const questionCount = ref(5)

const difficultyOptions: Array<{ label: string; value: Difficulty }> = [
  { label: '混合', value: 'mixed' },
  { label: '简单', value: 'easy' },
  { label: '中等', value: 'medium' },
  { label: '困难', value: 'hard' },
]
const difficulty = ref<Difficulty>('mixed')

function selectQuestionCount(count: number) {
  questionCount.value = count
}

function selectDifficulty(value: Difficulty) {
  difficulty.value = value
}

async function handleGenerate() {
  const trimmed = inputValue.value.trim()
  if (!trimmed) {
    uni.showToast({ title: '请输入学习内容', icon: 'none' })
    return
  }
  if (loading.value) return

  loading.value = true
  try {
    // 等待启动时的自动 mock 登录结束，保证首个请求尽量带上 token
    await waitForLogin()
    const quizData: QuizGenerateResponse = await generateQuiz(
      trimmed,
      questionCount.value,
      difficulty.value,
    )
    // 题目数据较大，放本地存储传递，避免路由参数长度限制；同时清空上一轮答题记录
    uni.setStorageSync(CURRENT_QUIZ_KEY, JSON.stringify(quizData))
    uni.removeStorageSync(ANSWER_RECORDS_KEY)
    uni.navigateTo({ url: '/pages/quiz/index' })
  } catch (err) {
    const message = err instanceof Error ? err.message : '生成失败，请稍后重试'
    uni.showToast({ title: message, icon: 'none', duration: 3000 })
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <view class="index-page">
    <view class="hero">
      <text class="hero-title">今天想闯哪一关？</text>
      <text class="hero-subtitle">输入一个知识点，AI 帮你出几道闯关题</text>
    </view>

    <view class="input-card">
      <text class="field-label">学习内容</text>
      <textarea
        v-model="inputValue"
        class="input-area"
        placeholder="例如：Python 函数定义与参数传递，帮我出几道题巩固一下"
        :maxlength="2000"
        auto-height
      />

      <view class="option-block">
        <text class="field-label">题量</text>
        <view class="chip-group">
          <view
            v-for="count in questionCountOptions"
            :key="count"
            class="chip"
            :class="{ active: questionCount === count }"
            @click="selectQuestionCount(count)"
          >
            <text>{{ count }} 题</text>
          </view>
        </view>
      </view>

      <view class="option-block">
        <text class="field-label">难度</text>
        <view class="chip-group">
          <view
            v-for="item in difficultyOptions"
            :key="item.value"
            class="chip"
            :class="{ active: difficulty === item.value }"
            @click="selectDifficulty(item.value)"
          >
            <text>{{ item.label }}</text>
          </view>
        </view>
      </view>

      <view
        class="btn-primary generate-btn"
        :class="{ 'is-loading': loading }"
        @click="handleGenerate"
      >
        <text>{{ loading ? 'AI 正在生成题目...' : '开始生成题目' }}</text>
      </view>
    </view>

    <text class="tip-text">生成后可逐题作答并查看解析，完成后可生成 AI 复盘报告</text>
  </view>
</template>

<style lang="scss" scoped>
.index-page {
  min-height: 100vh;
  padding: 48rpx 32rpx;
  box-sizing: border-box;
}

.hero {
  display: flex;
  flex-direction: column;
  margin-bottom: 40rpx;
}

.hero-title {
  font-size: 48rpx;
  font-weight: 700;
  color: #2b2118;
  margin-bottom: 16rpx;
}

.hero-subtitle {
  font-size: 28rpx;
  color: #8a7a6b;
}

.input-card {
  background-color: #fffbf8;
  border-radius: 24rpx;
  padding: 32rpx;
  box-shadow: 0 8rpx 24rpx rgba(95, 62, 28, 0.06);
}

.field-label {
  display: block;
  font-size: 26rpx;
  color: #6b5a48;
  margin-bottom: 16rpx;
}

.input-area {
  width: 100%;
  min-height: 180rpx;
  padding: 20rpx;
  box-sizing: border-box;
  font-size: 28rpx;
  line-height: 1.6;
  color: #2b2118;
  background-color: #f7f1ea;
  border-radius: 16rpx;
}

.option-block {
  margin-top: 28rpx;
}

.option-block .field-label {
  margin-bottom: 16rpx;
}

.chip-group {
  display: flex;
  flex-wrap: wrap;
}

.chip {
  padding: 14rpx 28rpx;
  margin: 0 16rpx 16rpx 0;
  border-radius: 999rpx;
  border: 2rpx solid #eadfd2;
  background-color: #fffbf8;
  color: #6b5a48;
  font-size: 26rpx;
}

.chip.active {
  border-color: #df5f1f;
  background-color: #fff3e6;
  color: #df5f1f;
  font-weight: 600;
}

.btn-primary {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 88rpx;
  border-radius: 999rpx;
  background: linear-gradient(135deg, #f08a3c, #df5f1f);
  color: #ffffff;
  font-size: 30rpx;
  font-weight: 600;
}

.generate-btn {
  margin-top: 36rpx;
}

.generate-btn.is-loading {
  opacity: 0.7;
}

.tip-text {
  display: block;
  margin-top: 28rpx;
  font-size: 24rpx;
  color: #a49380;
  text-align: center;
}
</style>
