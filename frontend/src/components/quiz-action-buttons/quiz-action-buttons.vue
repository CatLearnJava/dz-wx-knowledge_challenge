<script setup lang="ts">
// 闯关页底部操作按钮：上一题 / 继续 / 查看报告
withDefaults(
  defineProps<{
    showPrev?: boolean
    nextLabel?: string
  }>(),
  { showPrev: false, nextLabel: '' },
)

const emit = defineEmits<{
  (event: 'prev'): void
  (event: 'next'): void
}>()
</script>

<template>
  <view class="action-row">
    <wd-button
      v-if="showPrev"
      type="default"
      round
      size="large"
      custom-class="quiz-action-btn quiz-action-btn--secondary"
      @click="emit('prev')"
    >
      上一题
    </wd-button>
    <wd-button
      v-if="nextLabel"
      type="primary"
      plain
      round
      size="large"
      custom-class="quiz-action-btn quiz-action-btn--next"
      @click="emit('next')"
    >
      {{ nextLabel }}
    </wd-button>
  </view>
</template>

<style lang="scss" scoped>
.action-row {
  display: flex;
  align-items: center;
  gap: 20rpx;
  margin-top: 28rpx;
}
</style>
