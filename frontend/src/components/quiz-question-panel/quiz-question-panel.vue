<script setup lang="ts">
import type { Question } from '../../services/modules/quiz'
import OptionCard, {
  type OptionState,
} from '../option-card/option-card.vue'

// 闯关页题目区域：题干 + 选项列表 + 确认答案按钮
const props = defineProps<{
  question: Question
  selectedAnswers: string[]
  submitted: boolean
}>()

const emit = defineEmits<{
  (event: 'select', key: string): void
  (event: 'submit'): void
}>()

function getOptionState(key: string): OptionState {
  if (!props.submitted) {
    return props.selectedAnswers.includes(key) ? 'selected' : 'default'
  }
  const isCorrectAnswer = props.question.answer.includes(key)
  const isSelected = props.selectedAnswers.includes(key)
  if (isCorrectAnswer) return 'correct'
  if (isSelected) return 'wrong'
  return 'default'
}
</script>

<template>
  <view class="quiz-question-panel">
    <text class="quiz-stem">{{ question.stem }}</text>

    <view class="options-list">
      <option-card
        v-for="opt in question.options"
        :key="opt.key"
        :option-key="opt.key"
        :text="opt.text"
        :state="getOptionState(opt.key)"
        @select="emit('select', $event)"
      />
    </view>

    <wd-button
      v-if="!submitted && selectedAnswers.length > 0"
      type="primary"
      plain
      round
      block
      size="large"
      custom-class="quiz-submit-btn"
      @click="emit('submit')"
    >
      确认答案
    </wd-button>
  </view>
</template>

<style lang="scss" scoped>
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
</style>
