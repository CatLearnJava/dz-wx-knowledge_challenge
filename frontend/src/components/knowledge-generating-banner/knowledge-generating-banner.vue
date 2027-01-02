<script setup lang="ts">
// 知识库出题进行中的提示横幅
defineProps<{
  text: string
  fileName: string
}>()
</script>

<template>
  <view class="generating-banner">
    <wd-loading
      size="36rpx"
      color="var(--color-primary)"
      custom-class="generating-banner__spinner"
    />
    <view class="generating-banner__body">
      <text class="generating-banner__title">正在基于知识库生成闯关题</text>
      <text class="generating-banner__sub">{{ text }}</text>
      <text v-if="fileName" class="generating-banner__file">
        《{{ fileName }}》
      </text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.generating-banner {
  display: flex;
  align-items: center;
  margin-bottom: 20rpx;
  padding: 20rpx 24rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-primary-soft-border);
  background-color: var(--color-primary-soft);
}

.generating-banner__body {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
}

.generating-banner__title {
  font-size: 26rpx;
  font-weight: 700;
  color: var(--color-text);
}

.generating-banner__sub {
  margin-top: 6rpx;
  font-size: 24rpx;
  color: var(--color-primary);
  line-height: 1.4;
}

.generating-banner__file {
  margin-top: 4rpx;
  font-size: 22rpx;
  color: var(--color-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
