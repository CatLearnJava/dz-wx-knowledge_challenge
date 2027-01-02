<script setup lang="ts">
// 报告页底部固定操作栏：再来一组 / 返回首页
defineProps<{
  regenerating: boolean
}>()

const emit = defineEmits<{
  (event: 'again'): void
  (event: 'back'): void
}>()
</script>

<template>
  <view class="bottom-bar">
    <wd-button
      type="primary"
      round
      size="large"
      :loading="regenerating"
      :disabled="regenerating"
      loading-color="#ffffff"
      custom-class="report-bottom-btn report-bottom-btn--primary"
      @click="emit('again')"
    >
      {{ regenerating ? 'AI 正在生成题目...' : '再来一组' }}
    </wd-button>
    <wd-button
      type="primary"
      plain
      round
      size="large"
      :disabled="regenerating"
      custom-class="report-bottom-btn report-bottom-btn--secondary"
      @click="emit('back')"
    >
      返回首页
    </wd-button>
  </view>
</template>

<style lang="scss" scoped>
.bottom-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 30;
  display: flex;
  gap: 20rpx;
  padding: 16rpx 32rpx;
  padding-bottom: calc(16rpx + constant(safe-area-inset-bottom));
  padding-bottom: calc(16rpx + env(safe-area-inset-bottom));
  background-color: var(--color-bg);
  border-top: 2rpx solid var(--color-border);
}
</style>
