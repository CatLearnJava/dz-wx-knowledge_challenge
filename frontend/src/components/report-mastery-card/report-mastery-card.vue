<script setup lang="ts">
import AccuracyRing from '../accuracy-ring/accuracy-ring.vue'

// 报告页掌握度分区：环形进度 + 文字总结 + 进度条
defineProps<{
  value: number
  text: string
}>()
</script>

<template>
  <wd-card custom-class="report-section">
    <template #title>
      <text class="report-section__title">⏱ 掌握度</text>
    </template>
    <view class="mastery">
      <accuracy-ring :value="value" />
      <view class="mastery__detail">
        <text class="mastery__text">{{ text }}</text>
        <wd-progress
          :percentage="value"
          :duration="0"
          hide-text
          custom-class="mastery-progress"
        />
      </view>
    </view>
  </wd-card>
</template>

<style lang="scss" scoped>
.mastery {
  display: flex;
  align-items: center;
}

.mastery__detail {
  flex: 1;
  margin-left: 24rpx;
}

.mastery__text {
  display: block;
  margin-bottom: 18rpx;
  font-size: 27rpx;
  line-height: 1.65;
  color: var(--color-text-secondary);
}
</style>
