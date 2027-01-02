<script setup lang="ts">
import { onHide, onShow, onUnload } from '@dcloudio/uni-app'
import { useTheme } from '../../composables/useTheme'
import { useQuizGenerate } from '../../composables/useQuizGenerate'
import AppTabbar from '../../components/app-tabbar/app-tabbar.vue'
import GreetingCard from '../../components/greeting-card/greeting-card.vue'
import QuizInputCard from '../../components/quiz-input-card/quiz-input-card.vue'
import TipsSection from '../../components/tips-section/tips-section.vue'

// 正式首页（闯关 tab）：页面只负责模块编排；问候、输入、小贴士拆分为组件，出题轮询逻辑收敛到 composable
const { themeClass, applyNativeTheme } = useTheme()
const {
  loading,
  loadingText,
  handleGenerate,
  handlePageShow,
  handlePageHide,
  handlePageUnload,
} = useQuizGenerate()

onShow(() => {
  applyNativeTheme()
  handlePageShow()
})

onHide(() => {
  handlePageHide()
})

onUnload(() => {
  handlePageUnload()
})
</script>

<template>
  <view class="page-root index-page" :class="themeClass">
    <view class="page-container">
      <greeting-card />

      <text class="page-title">今天想闯哪一关？</text>

      <quiz-input-card
        :loading="loading"
        :loading-text="loadingText"
        @generate="handleGenerate"
      />

      <tips-section />
    </view>

    <app-tabbar active="index" />
  </view>
</template>

<style lang="scss" scoped>
.index-page {
  min-height: 100vh;
  padding-bottom: calc(128rpx + env(safe-area-inset-bottom));
}

.page-title {
  display: block;
  margin-bottom: 24rpx;
  font-size: 44rpx;
  font-weight: 800;
  line-height: 1.3;
  color: var(--color-text);
}
</style>
