<script setup lang="ts">
import XpPill from '../xp-pill/xp-pill.vue'

// 报告页头部：主题条、结果标题与答对/答错统计
defineProps<{
  title: string
  xpRewarded: boolean
  gainXp: number
  xpUnsettledLabel: string
  reportTitle: string
  reportTitleEmoji: string
  correctCount: number
  wrongCount: number
}>()
</script>

<template>
  <wd-card custom-class="report-topic-card">
    <view class="topic-bar">
      <text class="topic-bar__title">{{ title }}</text>
      <xp-pill v-if="xpRewarded" :label="`+${gainXp} XP`" :with-star="false" />
      <wd-tag
        v-else
        round
        color="var(--color-text-secondary)"
        bg-color="var(--color-surface-muted)"
        custom-class="report-guest-tag"
      >
        {{ xpUnsettledLabel }}
      </wd-tag>
    </view>
  </wd-card>

  <view class="report-title-row">
    <text class="report-title-emoji">{{ reportTitleEmoji }}</text>
    <text class="report-title">{{ reportTitle }}</text>
  </view>
  <text class="report-subtitle">先看结果，再看错因，最后给你下一步建议。</text>

  <view class="stat-row">
    <wd-tag
      round
      color="var(--color-success-text)"
      bg-color="var(--color-success-soft)"
      custom-class="report-stat-tag report-stat-tag--correct"
    >
      ✓ 答对 {{ correctCount }} 题
    </wd-tag>
    <wd-tag
      round
      color="var(--color-danger-text)"
      bg-color="var(--color-danger-soft)"
      custom-class="report-stat-tag report-stat-tag--wrong"
    >
      ✗ 答错 {{ wrongCount }} 题
    </wd-tag>
  </view>
</template>

<style lang="scss" scoped>
.topic-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.topic-bar__title {
  flex: 1;
  margin-right: 16rpx;
  font-size: 28rpx;
  font-weight: 600;
  color: var(--color-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.report-title-row {
  display: flex;
  align-items: center;
  margin-bottom: 12rpx;
}

.report-title-emoji {
  margin-right: 12rpx;
  font-size: 46rpx;
  line-height: 1;
}

.report-title {
  font-size: 48rpx;
  font-weight: 800;
  line-height: 1.3;
  color: var(--color-text);
}

.report-subtitle {
  display: block;
  margin-bottom: 22rpx;
  font-size: 26rpx;
  line-height: 1.5;
  color: var(--color-text-secondary);
}

.stat-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
  margin-bottom: 20rpx;
}
</style>
