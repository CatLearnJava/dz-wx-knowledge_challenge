<script setup lang="ts">
// 答题结果反馈：结果条（答对/答错 + 经验值）+ 解析卡；游客态不展示加经验
withDefaults(
  defineProps<{
    correct: boolean
    explanation: string
    showXp?: boolean
  }>(),
  { showXp: true },
)
</script>

<template>
  <view class="answer-feedback">
    <view class="answer-feedback__bar" :class="correct ? 'is-correct' : 'is-wrong'">
      <text class="answer-feedback__result">{{ correct ? '✓ 答对啦' : '✕ 答错了' }}</text>
      <text v-if="showXp" class="answer-feedback__xp">{{ correct ? '+2 经验值' : '+0 经验值' }}</text>
    </view>
    <view class="answer-feedback__explain">
      <text class="answer-feedback__explain-title">解析：</text>
      <text class="answer-feedback__explain-text">{{ explanation }}</text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.answer-feedback {
  margin-top: 24rpx;
}

.answer-feedback__bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18rpx 24rpx;
  border-radius: var(--radius-sm);
  font-size: 26rpx;
  font-weight: 600;
}

.answer-feedback__bar.is-correct {
  background-color: var(--color-success-soft);
  border: 2rpx solid var(--color-success-border);
  color: var(--color-success-text);
}

.answer-feedback__bar.is-wrong {
  background-color: var(--color-danger-soft);
  border: 2rpx solid var(--color-danger-border);
  color: var(--color-danger-text);
}

.answer-feedback__explain {
  margin-top: 16rpx;
  padding: 24rpx;
  border-radius: var(--radius-sm);
  background-color: var(--color-explain-bg);
  border: 2rpx solid var(--color-explain-border);
}

.answer-feedback__explain-title {
  display: block;
  margin-bottom: 10rpx;
  font-size: 26rpx;
  font-weight: 700;
  color: var(--color-explain-title);
}

.answer-feedback__explain-text {
  display: block;
  font-size: 27rpx;
  line-height: 1.7;
  color: var(--color-text);
}
</style>
