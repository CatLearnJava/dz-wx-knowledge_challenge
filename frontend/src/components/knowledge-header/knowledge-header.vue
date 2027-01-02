<script setup lang="ts">
// 知识库页顶部标题与可用文档数量
defineProps<{
  readyCount: number
  isLoggedIn: boolean
}>()
</script>

<template>
  <view class="kb-header">
    <view>
      <text class="kb-header__title">知识库</text>
      <text class="kb-header__subtitle">
        上传学习资料，AI 基于文档出题；文档保留 7 天
      </text>
    </view>
    <view v-if="isLoggedIn && readyCount > 0" class="kb-header__count">
      <text class="kb-header__count-num">{{ readyCount }}</text>
      <text class="kb-header__count-label">篇可用</text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.kb-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 24rpx;
}

.kb-header__title {
  display: block;
  font-size: 44rpx;
  font-weight: 800;
  color: var(--color-text);
  line-height: 1.25;
}

.kb-header__subtitle {
  display: block;
  margin-top: 8rpx;
  font-size: 24rpx;
  color: var(--color-text-secondary);
  line-height: 1.5;
}

.kb-header__count {
  display: flex;
  flex-direction: column;
  align-items: center;
  flex-shrink: 0;
  padding: 12rpx 20rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-primary-soft-border);
  background-color: var(--color-primary-soft);
}

.kb-header__count-num {
  font-size: 32rpx;
  font-weight: 800;
  color: var(--color-primary);
  line-height: 1.1;
}

.kb-header__count-label {
  margin-top: 4rpx;
  font-size: 20rpx;
  color: var(--color-text-secondary);
}
</style>
