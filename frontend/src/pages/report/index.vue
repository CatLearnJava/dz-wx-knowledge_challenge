<script setup lang="ts">
import { onLoad, onShow, onUnload } from '@dcloudio/uni-app'
import { useTheme } from '../../composables/useTheme'
import { useReportPage } from '../../composables/useReportPage'
import ReportStateCard from '../../components/report-state-card/report-state-card.vue'
import ReportHeader from '../../components/report-header/report-header.vue'
import ReportMasteryCard from '../../components/report-mastery-card/report-mastery-card.vue'
import ReportDetailSections from '../../components/report-detail-sections/report-detail-sections.vue'
import ReportBottomBar from '../../components/report-bottom-bar/report-bottom-bar.vue'

// 通关报告页：页面只负责模块编排；报告生成、历史回看与“再来一组”逻辑收敛到 composable
const { themeClass, applyNativeTheme } = useTheme()
const {
  loading,
  detailLoading,
  regenerating,
  errorMessage,
  canRetry,
  report,
  quizData,
  xpRewarded,
  gainXp,
  xpUnsettledLabel,
  correctCount,
  wrongCount,
  displayAccuracy,
  reportTitle,
  reportTitleEmoji,
  masteryText,
  reviewItems,
  handleLoad,
  handlePageUnload,
  handleRetry,
  handleAgain,
  handleBackHome,
} = useReportPage()

onShow(() => {
  applyNativeTheme()
})

onLoad((options) => {
  handleLoad(options)
})

onUnload(() => {
  handlePageUnload()
})
</script>

<template>
  <view class="page-root report-page" :class="themeClass">
    <view
      class="page-container report-content"
      :class="{
        'with-bottom-bar':
          !detailLoading && !loading && !errorMessage && report,
      }"
    >
      <!-- 服务端历史详情加载中 -->
      <report-state-card
        v-if="detailLoading"
        emoji="📖"
        title="正在加载闯关记录..."
        desc="马上为你展示这次闯关的复盘报告。"
      />

      <!-- 生成中 -->
      <report-state-card
        v-else-if="loading"
        emoji="🧠"
        title="AI 正在生成复盘报告..."
        desc="先看结果，再看错因，最后给你下一步建议。"
      />

      <!-- 失败 / 缺少数据 -->
      <report-state-card
        v-else-if="errorMessage"
        emoji="⚠️"
        :title="errorMessage"
        error
        :show-retry="canRetry"
        show-back
        @retry="handleRetry"
        @back="handleBackHome"
      />

      <!-- 报告内容 -->
      <template v-else-if="report">
        <report-header
          :title="quizData?.title || ''"
          :xp-rewarded="xpRewarded"
          :gain-xp="gainXp"
          :xp-unsettled-label="xpUnsettledLabel"
          :report-title="reportTitle"
          :report-title-emoji="reportTitleEmoji"
          :correct-count="correctCount"
          :wrong-count="wrongCount"
        />

        <report-mastery-card :value="displayAccuracy" :text="masteryText" />

        <report-detail-sections :report="report" :review-items="reviewItems" />
      </template>
    </view>

    <!-- 底部固定操作 -->
    <report-bottom-bar
      v-if="!loading && !errorMessage && report"
      :regenerating="regenerating"
      @again="handleAgain"
      @back="handleBackHome"
    />
  </view>
</template>

<style lang="scss" scoped>
.report-page {
  min-height: 100vh;
}

.report-content.with-bottom-bar {
  padding-bottom: calc(180rpx + env(safe-area-inset-bottom));
}
</style>
