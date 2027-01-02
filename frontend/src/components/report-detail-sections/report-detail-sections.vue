<script setup lang="ts">
import type { ReportGenerateResponse } from '../../services/modules/report'
import type { ReportReviewItem } from '../../composables/useReportPage'

// 报告页内容分区：薄弱知识点、知识总结、建议、分享金句、题目回顾
defineProps<{
  report: ReportGenerateResponse
  reviewItems: ReportReviewItem[]
}>()
</script>

<template>
  <wd-card custom-class="report-section">
    <template #title>
      <text class="report-section__title">
        ⚠️ 最该补的 {{ report.weak_points.length }} 点
      </text>
    </template>
    <text v-if="report.weak_points.length === 0" class="body-text">
      暂无薄弱知识点，继续保持～
    </text>
    <text
      v-for="(point, index) in report.weak_points"
      :key="`weak-${index}`"
      class="list-item"
    >
      {{ index + 1 }}. {{ point }}
    </text>
  </wd-card>

  <wd-card custom-class="report-section">
    <template #title>
      <text class="report-section__title">📝 知识总结</text>
    </template>
    <text
      v-for="(line, index) in report.three_line_summary"
      :key="`summary-${index}`"
      class="paragraph"
    >
      {{ line }}
    </text>
  </wd-card>

  <wd-card custom-class="report-section">
    <template #title>
      <text class="report-section__title">💡 建议</text>
    </template>
    <text v-if="report.advice.length === 0" class="body-text">暂无建议</text>
    <view
      v-for="(item, index) in report.advice"
      :key="`advice-${index}`"
      class="advice-item"
    >
      <text class="advice-dot">•</text>
      <text class="advice-text">{{ item }}</text>
    </view>
  </wd-card>

  <wd-card custom-class="report-section">
    <template #title>
      <text class="report-section__title">✨ 分享金句</text>
    </template>
    <text class="quote-text">{{ report.share_quote }}</text>
  </wd-card>

  <wd-card custom-class="report-section">
    <template #title>
      <text class="report-section__title">📖 题目回顾</text>
    </template>
    <view v-for="item in reviewItems" :key="item.id" class="review-item">
      <text class="review-stem">{{ item.order }}. {{ item.stem }}</text>
      <image
        v-if="item.imageUrl"
        class="review-image"
        :src="item.imageUrl"
        mode="aspectFit"
      />
      <text
        class="review-result"
        :class="item.isCorrect ? 'is-correct' : 'is-wrong'"
      >
        {{ item.isCorrect ? '✓ 答对了' : '✗ 答错了' }}
      </text>
      <text class="review-explain">{{ item.explanation }}</text>
    </view>
  </wd-card>
</template>

<style lang="scss" scoped>
.body-text {
  font-size: 27rpx;
  line-height: 1.7;
  color: var(--color-text-secondary);
}

.list-item {
  display: block;
  font-size: 27rpx;
  line-height: 1.85;
  color: var(--color-text);
}

.paragraph {
  display: block;
  margin-bottom: 16rpx;
  font-size: 27rpx;
  line-height: 1.7;
  color: var(--color-text-secondary);
}

.paragraph:last-child {
  margin-bottom: 0;
}

.advice-item {
  display: flex;
  align-items: flex-start;
  margin-bottom: 12rpx;
}

.advice-item:last-child {
  margin-bottom: 0;
}

.advice-dot {
  width: 24rpx;
  color: var(--color-primary);
  font-weight: 700;
  line-height: 1.65;
}

.advice-text {
  flex: 1;
  font-size: 27rpx;
  line-height: 1.65;
  color: var(--color-text);
}

.quote-text {
  font-size: 30rpx;
  font-weight: 700;
  line-height: 1.7;
  color: var(--color-primary);
}

.review-item {
  padding: 22rpx;
  margin-bottom: 18rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
}

.review-item:last-child {
  margin-bottom: 0;
}

.review-stem {
  display: block;
  margin-bottom: 10rpx;
  font-size: 27rpx;
  font-weight: 600;
  line-height: 1.55;
  color: var(--color-text);
}

.review-image {
  display: block;
  width: 100%;
  height: 320rpx;
  margin-bottom: 12rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
}

.review-result {
  display: block;
  margin-bottom: 10rpx;
  font-size: 24rpx;
  font-weight: 600;
}

.review-result.is-correct {
  color: var(--color-success-text);
}

.review-result.is-wrong {
  color: var(--color-danger-text);
}

.review-explain {
  display: block;
  font-size: 25rpx;
  line-height: 1.7;
  color: var(--color-text-secondary);
}
</style>
