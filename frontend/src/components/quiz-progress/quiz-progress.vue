<script setup lang="ts">
import { computed } from 'vue'

// 闯关页顶部进度：题号进度条 + 题数/答对数文案，右侧插槽放 XP 胶囊
const props = defineProps<{
  current: number // 当前题序号（从 1 开始）
  total: number
  correct: number
}>()

const percent = computed(() => {
  if (props.total <= 0) return 0
  return Math.min(100, Math.max(0, (props.current / props.total) * 100))
})
</script>

<template>
  <view class="quiz-progress">
    <view class="quiz-progress__head">
      <text class="quiz-progress__head-num">第 {{ current }} / {{ total }} 题</text>
      <slot name="right" />
    </view>
    <view class="quiz-progress__track">
      <view class="quiz-progress__fill" :style="{ width: `${percent}%` }" />
    </view>
    <view class="quiz-progress__meta">
      <text>第 {{ current }} 题 / 共 {{ total }} 题</text>
      <text>答对 {{ correct }} 题</text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.quiz-progress {
  margin-bottom: 28rpx;
}

.quiz-progress__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16rpx;
}

.quiz-progress__head-num {
  font-size: 26rpx;
  font-weight: 600;
  color: var(--color-text-secondary);
}

.quiz-progress__track {
  height: 12rpx;
  border-radius: var(--radius-pill);
  background-color: var(--color-surface-muted);
  border: 2rpx solid var(--color-border);
  overflow: hidden;
}

.quiz-progress__fill {
  height: 100%;
  border-radius: var(--radius-pill);
  background: var(--color-primary-gradient);
  transition: width 0.2s ease;
}

.quiz-progress__meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 12rpx;
  font-size: 24rpx;
  color: var(--color-text-tertiary);
}
</style>
