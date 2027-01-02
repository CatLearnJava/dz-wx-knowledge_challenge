<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Difficulty } from '../../services/modules/quiz'
import { createDebouncedHandler } from '../../directives/debounce'

// 首页出题输入卡片：学习内容输入、题量与难度选择、发起生成
const props = defineProps<{
  loading: boolean
  loadingText: string
}>()

const emit = defineEmits<{
  (
    event: 'generate',
    payload: { input: string; questionCount: number; difficulty: Difficulty },
  ): void
}>()

const inputValue = ref('')
const questionCountOptions = [3, 4, 5, 6, 7, 8, 9, 10]
const questionCount = ref(5)

const difficultyOptions: Array<{ label: string; value: Difficulty }> = [
  { label: '混合', value: 'mixed' },
  { label: '简单', value: 'easy' },
  { label: '中等', value: 'medium' },
  { label: '困难', value: 'hard' },
]
const difficulty = ref<Difficulty>('mixed')
const difficultyLabel = computed(
  () =>
    difficultyOptions.find((item) => item.value === difficulty.value)?.label ??
    '混合',
)

function handleQuestionCountConfirm(event: { value: string | number }) {
  const count = Number(event.value)
  if (questionCountOptions.includes(count)) questionCount.value = count
}

function handleDifficultyConfirm(event: { value: string | number }) {
  const item = difficultyOptions.find((option) => option.value === event.value)
  if (item) difficulty.value = item.value
}

const handleGenerateDebounced = createDebouncedHandler(() => {
  if (props.loading) return
  emit('generate', {
    input: inputValue.value,
    questionCount: questionCount.value,
    difficulty: difficulty.value,
  })
}, 300)
</script>

<template>
  <wd-card custom-class="quiz-input-card">
    <view class="input-card__head">
      <wd-tag
        round
        color="var(--color-primary)"
        bg-color="var(--color-primary-soft)"
        custom-class="input-label"
      >
        输入你想学的内容
      </wd-tag>
      <view class="fish-icon">
        <text>🐟</text>
      </view>
    </view>

    <view class="input-box">
      <wd-textarea
        v-model="inputValue"
        placeholder="例如：Python 函数基础，帮我出几道题巩固一下"
        placeholder-style="color: var(--color-text-tertiary); font-size: 28rpx;"
        :maxlength="2000"
        auto-height
        no-border
        custom-class="quiz-textarea"
      />
    </view>

    <view class="option-row" :class="{ 'is-disabled': loading }">
      <wd-picker
        :model-value="questionCount"
        :columns="questionCountOptions"
        :disabled="loading"
        :z-index="2000"
        custom-class="select-field"
        @confirm="handleQuestionCountConfirm"
      >
        <view class="select-field__inner">
          <text class="select-field__label">题量</text>
          <view class="select-field__value">
            <text class="select-field__text">{{ questionCount }} 题</text>
            <wd-icon
              name="arrow-down"
              size="24rpx"
              color="var(--color-text-tertiary)"
              custom-class="select-field__arrow"
            />
          </view>
        </view>
      </wd-picker>

      <view class="option-row__divider" />

      <wd-picker
        :model-value="difficulty"
        :columns="difficultyOptions"
        :disabled="loading"
        :z-index="2000"
        custom-class="select-field"
        @confirm="handleDifficultyConfirm"
      >
        <view class="select-field__inner">
          <text class="select-field__label">难度</text>
          <view class="select-field__value">
            <text class="select-field__text">{{ difficultyLabel }}</text>
            <wd-icon
              name="arrow-down"
              size="24rpx"
              color="var(--color-text-tertiary)"
              custom-class="select-field__arrow"
            />
          </view>
        </view>
      </wd-picker>
    </view>

    <wd-button
      type="primary"
      size="large"
      block
      round
      :loading="loading"
      loading-color="#ffffff"
      custom-class="generate-btn"
      @click="handleGenerateDebounced"
    >
      {{ loading ? loadingText : '开始生成题目' }}
    </wd-button>
  </wd-card>
</template>

<style lang="scss" scoped>
.input-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16rpx;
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
  overflow: hidden;
}

.option-row {
  display: flex;
  align-items: stretch;
  margin-bottom: 12rpx;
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

.select-field__inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 18rpx 24rpx;
  box-sizing: border-box;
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
</style>
