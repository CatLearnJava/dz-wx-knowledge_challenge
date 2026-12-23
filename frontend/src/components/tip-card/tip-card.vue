<script setup lang="ts">
// 学习小贴士卡片
defineProps<{
  icon: string
  text: string
}>()
</script>

<template>
  <view class="tip-card">
    <text class="tip-card__icon">{{ icon }}</text>
    <text class="tip-card__text">{{ text }}</text>
  </view>
</template>

<style lang="scss" scoped>
.tip-card {
  display: flex;
  align-items: center;
  padding: 22rpx 24rpx;
  margin-bottom: 16rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-sizing: border-box;
}

.tip-card__icon {
  margin-right: 14rpx;
  font-size: 34rpx;
  line-height: 1;
}

.tip-card__text {
  flex: 1;
  font-size: 26rpx;
  line-height: 1.5;
  color: var(--color-text-secondary);
}
</style>
