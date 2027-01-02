<script setup lang="ts">
import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { onReachBottom, onShow } from '@dcloudio/uni-app'
import { isLoggedIn } from '../../services/api'
import { useTheme } from '../../composables/useTheme'
import {
  useProfileHistory,
  type HistoryCardItem,
} from '../../composables/useProfileHistory'
import { useUserStore } from '../../stores/user'
import { useHistoryStore } from '../../stores/history'
import type { ThemeId } from '../../theme/themes'
import AppTabbar from '../../components/app-tabbar/app-tabbar.vue'
import XpPill from '../../components/xp-pill/xp-pill.vue'
import ProfileAvatar from '../../components/profile-avatar/profile-avatar.vue'
import NicknameEditor from '../../components/nickname-editor/nickname-editor.vue'
import ThemePicker from '../../components/theme-picker/theme-picker.vue'
import HistoryRecordCard from '../../components/history-record-card/history-record-card.vue'

// “我的”页：只负责页面布局与模块编排；头像、昵称、主题、历史逻辑拆分到组件/composable
const { themeId, themeClass, themeOptions, setTheme, applyNativeTheme } = useTheme()
const userStore = useUserStore()
const { userInfo } = storeToRefs(userStore)
const historyStore = useHistoryStore()
const { localItems } = storeToRefs(historyStore)
const { historyList, hasMore, loadingHistory, refreshHistory, handleLoadMore } =
  useProfileHistory()

const stats = computed(() => {
  if (isLoggedIn.value) {
    return {
      quizCount: userInfo.value.quiz_count ?? 0,
      correctTotal: userInfo.value.correct_count ?? 0,
      avgAccuracy: userInfo.value.average_accuracy ?? 0,
    }
  }
  const list = localItems.value
  const quizCount = list.length
  const correctTotal = list.reduce((sum, item) => sum + item.correctCount, 0)
  const avgAccuracy =
    quizCount > 0
      ? Math.round(list.reduce((sum, item) => sum + item.accuracy, 0) / quizCount)
      : 0
  return { quizCount, correctTotal, avgAccuracy }
})

onShow(() => {
  applyNativeTheme()
  void refreshHistory()
})

onReachBottom(() => {
  void handleLoadMore()
})

function handleThemeSelect(id: ThemeId) {
  setTheme(id)
}

function handleRecordClick(item: HistoryCardItem) {
  uni.navigateTo({
    url: `/pages/report/index?quiz_id=${encodeURIComponent(item.quizId)}`,
  })
}
</script>

<template>
  <view class="page-root my-page" :class="themeClass">
    <view class="page-container my-content">
      <!-- 个人资料（登录态可编辑昵称；点击头像可预览/更换） -->
      <view class="profile">
        <profile-avatar />
        <nickname-editor />
        <text class="profile__motto">每天闯关一点点，进步看得见</text>
      </view>

      <!-- 闯关统计（登录态服务端 / 游客态本地） -->
      <wd-card custom-class="stats-card">
        <view class="stat-item">
          <text class="stat-value">{{ stats.quizCount }}</text>
          <text class="stat-label">闯关次数</text>
        </view>
        <view class="stat-item">
          <text class="stat-value">{{ stats.correctTotal }}</text>
          <text class="stat-label">答对题数</text>
        </view>
        <view class="stat-item">
          <text class="stat-value">{{ stats.avgAccuracy }}%</text>
          <text class="stat-label">平均正确率</text>
        </view>
      </wd-card>

      <!-- 经验值 -->
      <wd-card custom-class="xp-card">
        <text class="xp-card__label">经验值</text>
        <xp-pill v-if="isLoggedIn" :label="userInfo.total_xp" />
        <view v-else class="guest-pill">
          <text>游客模式 · 不累计经验</text>
        </view>
      </wd-card>

      <!-- 主题色切换 -->
      <theme-picker
        :theme-id="themeId"
        :options="themeOptions"
        @select="handleThemeSelect"
      />

      <!-- 闯关记录（登录态服务端分页 / 游客态本地） -->
      <view class="records-section">
        <text class="records-title">闯关记录</text>
        <view v-if="historyList.length === 0" class="empty-records">
          <text class="empty-records__text">暂无闯关记录，快去闯一关吧</text>
        </view>
        <view v-else class="record-list">
          <history-record-card
            v-for="item in historyList"
            :key="item.quizId"
            :item="item"
            @select="handleRecordClick"
          />
          <wd-button
            v-if="hasMore"
            type="primary"
            plain
            round
            block
            :loading="loadingHistory"
            custom-class="load-more-btn"
            @click="handleLoadMore"
          >
            {{ loadingHistory ? '加载中...' : '加载更多' }}
          </wd-button>
        </view>
      </view>
    </view>

    <app-tabbar active="my" />
  </view>
</template>

<style lang="scss" scoped>
.my-page {
  min-height: 100vh;
  padding-bottom: calc(128rpx + env(safe-area-inset-bottom));
}

.my-content {
  padding-right: 20rpx;
  padding-left: 20rpx;
}

.profile {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 24rpx 0 32rpx;
}

.profile__motto {
  font-size: 24rpx;
  color: var(--color-text-tertiary);
}

:deep(.stats-card) {
  padding: 28rpx 12rpx;
  margin: 0 0 20rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
  line-height: 1.5;
}

:deep(.stats-card .wd-card__content) {
  display: flex;
  align-items: center;
  width: 100%;
}

.stat-item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.stat-value {
  font-size: 40rpx;
  font-weight: 800;
  color: var(--color-primary);
  line-height: 1.2;
}

.stat-label {
  margin-top: 10rpx;
  font-size: 22rpx;
  color: var(--color-text-secondary);
}

:deep(.xp-card) {
  padding: 24rpx;
  margin: 0 0 20rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
  line-height: 1.5;
}

:deep(.xp-card .wd-card__content) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.xp-card__label {
  font-size: 28rpx;
  font-weight: 700;
  color: var(--color-text);
}

.records-title {
  display: block;
  margin-bottom: 20rpx;
  font-size: 30rpx;
  font-weight: 700;
  color: var(--color-text);
}

.empty-records {
  padding: 64rpx 24rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  text-align: center;
}

.empty-records__text {
  font-size: 26rpx;
  color: var(--color-text-tertiary);
}

.record-list {
  display: flex;
  flex-direction: column;
  gap: 20rpx;
}

:deep(.load-more-btn) {
  width: 100%;
  margin-top: 0;
}
</style>
