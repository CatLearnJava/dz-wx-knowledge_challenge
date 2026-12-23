<script setup lang="ts">
// 报告页通用分区卡片：标题 + 内容插槽
defineProps<{
  title: string
}>()
</script>

<template>
  <view class="report-section">
    <text class="report-section__title">{{ title }}</text>
    <view class="report-section__body">
      <slot />
    </view>
  </view>
</template>

<style lang="scss" scoped>
.report-section {
  padding: 28rpx;
  margin-bottom: 20rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
  box-sizing: border-box;
}

.report-section__title {
  display: block;
  margin-bottom: 20rpx;
  font-size: 30rpx;
  font-weight: 700;
  color: var(--color-text);
}

.report-section__body {
  display: flex;
  flex-direction: column;
}
</style>
