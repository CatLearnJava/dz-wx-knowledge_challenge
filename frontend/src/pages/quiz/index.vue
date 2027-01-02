<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { onLoad, onShow, onUnload } from '@dcloudio/uni-app'
import { isLoggedIn } from '../../services/api'
import { useUserStore } from '../../stores/user'
import { useTheme } from '../../composables/useTheme'
import { useQuizSession } from '../../composables/useQuizSession'
import XpPill from '../../components/xp-pill/xp-pill.vue'
import QuizProgress from '../../components/quiz-progress/quiz-progress.vue'
import QuizQuestionPanel from '../../components/quiz-question-panel/quiz-question-panel.vue'
import QuizActionButtons from '../../components/quiz-action-buttons/quiz-action-buttons.vue'
import QuizEmptyState from '../../components/quiz-empty-state/quiz-empty-state.vue'
import AnswerFeedback from '../../components/answer-feedback/answer-feedback.vue'

// 闯关页：页面只负责模块编排；答题状态与提交逻辑收敛到 composable，题目/操作区/空态拆分为组件
const { themeClass, applyNativeTheme } = useTheme()
const userStore = useUserStore()
const { userInfo } = storeToRefs(userStore)
const {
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
} = useQuizSession()

onShow(() => {
  applyNativeTheme()
})

onLoad((options) => {
  loadQuiz(options)
})

onUnload(() => {
  cleanupOnUnload()
})
</script>

<template>
  <view class="page-root quiz-page" :class="themeClass">
    <!-- 加载失败兜底 -->
    <quiz-empty-state
      v-if="!quizData || !currentQuestion"
      @back="handleBackHome"
    />

    <!-- 答题中 -->
    <template v-else>
      <quiz-progress
        :current="currentIndex + 1"
        :total="totalQuestions"
        :correct="correctCount"
      >
        <template #right>
          <xp-pill v-if="isLoggedIn" :label="userInfo.total_xp" />
          <wd-tag
            v-else
            round
            color="var(--color-text-secondary)"
            bg-color="var(--color-surface-muted)"
            custom-class="quiz-guest-tag"
          >
            游客模式
          </wd-tag>
        </template>
      </quiz-progress>

      <quiz-question-panel
        :question="currentQuestion"
        :selected-answers="selectedAnswers"
        :submitted="submitted"
        @select="handleOptionClick"
        @submit="handleSubmit"
      />

      <!-- 已提交：结果、解析与翻页 -->
      <template v-if="submitted">
        <answer-feedback
          :correct="isCurrentCorrect"
          :explanation="currentQuestion.explanation"
          :show-xp="isLoggedIn"
        />
        <quiz-action-buttons
          :show-prev="currentIndex > 0"
          :next-label="currentIndex < totalQuestions - 1 ? '继续 →' : '查看报告 →'"
          @prev="handlePrev"
          @next="handleNext"
        />
      </template>

      <!-- 未提交但可回看上一题 -->
      <quiz-action-buttons
        v-else-if="currentIndex > 0"
        :show-prev="true"
        @prev="handlePrev"
      />
    </template>
  </view>
</template>

<style lang="scss" scoped>
.quiz-page {
  min-height: 100vh;
  padding: 24rpx 32rpx 64rpx;
  box-sizing: border-box;
}
</style>
