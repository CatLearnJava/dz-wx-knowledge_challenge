<script setup lang="ts">
import { computed, ref } from 'vue'
import { onReachBottom, onShow } from '@dcloudio/uni-app'
import { isLoggedIn } from '../../services/api'
import { setCachedUser, waitForLogin } from '../../services/modules/auth'
import { updateMe, type UserInfo } from '../../services/modules/user'
import {
  getQuizHistory,
  type ServerHistoryItem,
} from '../../services/modules/history'
import { useTheme } from '../../composables/useTheme'
import { useUserInfo } from '../../composables/useUserInfo'
import { getHistoryList, type LocalHistoryItem } from '../../utils/quiz-history'
import type { ThemeId } from '../../theme/themes'
import AppTabbar from '../../components/app-tabbar/app-tabbar.vue'
import XpPill from '../../components/xp-pill/xp-pill.vue'

// “我的”页：用户资料 + 闯关统计/记录（登录态服务端、游客态本地）+ 主题色切换 + 知识库入口占位
interface HistoryCardItem {
  quizId: string
  title: string
  accuracy: number
  questionCount: number
}

const PAGE_SIZE = 10

const { themeId, themeClass, themeOptions, setTheme, applyNativeTheme } = useTheme()
const { userInfo, refreshUserInfo } = useUserInfo()

const localHistoryList = ref<LocalHistoryItem[]>([])
const serverHistoryList = ref<HistoryCardItem[]>([])
const serverPage = ref(1)
const serverTotal = ref(0)
const loadingHistory = ref(false)

const editingNickname = ref(false)
const nicknameDraft = ref('')
const savingNickname = ref(false)
const savingAvatar = ref(false)

const nickname = computed(() => userInfo.value.nickname || '学习者')
const avatarFallbackText = computed(() => nickname.value.slice(0, 1) || '学')

const historyList = computed<HistoryCardItem[]>(() => {
  if (isLoggedIn.value) return serverHistoryList.value
  return localHistoryList.value.map((item) => ({
    quizId: item.quizId,
    title: item.title,
    accuracy: item.accuracy,
    questionCount: item.questionCount,
  }))
})

const hasMore = computed(
  () => isLoggedIn.value && serverHistoryList.value.length < serverTotal.value,
)

const stats = computed(() => {
  if (isLoggedIn.value) {
    return {
      quizCount: userInfo.value.quiz_count ?? 0,
      correctTotal: userInfo.value.correct_count ?? 0,
      avgAccuracy: userInfo.value.average_accuracy ?? 0,
    }
  }
  const list = localHistoryList.value
  const quizCount = list.length
  const correctTotal = list.reduce((sum, item) => sum + item.correctCount, 0)
  const avgAccuracy =
    quizCount > 0
      ? Math.round(list.reduce((sum, item) => sum + item.accuracy, 0) / quizCount)
      : 0
  return { quizCount, correctTotal, avgAccuracy }
})

function mapServerItem(item: ServerHistoryItem): HistoryCardItem {
  return {
    quizId: item.quiz_id,
    title: item.title,
    accuracy: Math.round(item.accuracy),
    questionCount: item.question_count,
  }
}

async function loadServerPage(targetPage: number, reset: boolean) {
  if (loadingHistory.value) return
  loadingHistory.value = true
  try {
    const data = await getQuizHistory(targetPage, PAGE_SIZE)
    const items = data.items.map(mapServerItem)
    serverHistoryList.value = reset ? items : [...serverHistoryList.value, ...items]
    serverPage.value = data.page
    serverTotal.value = data.total
  } catch {
    if (reset) {
      serverHistoryList.value = []
      serverTotal.value = 0
    }
  } finally {
    loadingHistory.value = false
  }
}

async function refreshHistory() {
  if (!isLoggedIn.value) localHistoryList.value = getHistoryList()
  await waitForLogin()
  if (!isLoggedIn.value) {
    localHistoryList.value = getHistoryList()
    return
  }
  await loadServerPage(1, true)
}

async function handleLoadMore() {
  if (!isLoggedIn.value || !hasMore.value || loadingHistory.value) return
  await loadServerPage(serverPage.value + 1, false)
}

onShow(() => {
  applyNativeTheme()
  void refreshUserInfo()
  void refreshHistory()
})

onReachBottom(() => {
  void handleLoadMore()
})

function handleThemeSelect(id: ThemeId) {
  setTheme(id)
}

function handleKnowledgeClick() {
  uni.showToast({ title: '知识库功能即将上线', icon: 'none' })
}

function handleRecordClick(item: HistoryCardItem) {
  uni.navigateTo({
    url: `/pages/report/index?quiz_id=${encodeURIComponent(item.quizId)}`,
  })
}

function applyUpdatedUser(updated: UserInfo) {
  userInfo.value = updated
  setCachedUser(updated)
}

function startEditNickname() {
  if (!isLoggedIn.value || savingNickname.value) return
  nicknameDraft.value = userInfo.value.nickname || ''
  editingNickname.value = true
}

function cancelEditNickname() {
  if (savingNickname.value) return
  editingNickname.value = false
  nicknameDraft.value = ''
}

function handleNicknameInput(event: Event) {
  const detail = (event as unknown as { detail?: { value?: string } }).detail
  nicknameDraft.value = detail?.value ?? ''
}

async function handleSaveNickname() {
  if (savingNickname.value) return
  const trimmed = nicknameDraft.value.trim()
  if (!trimmed) {
    uni.showToast({ title: '昵称不能为空', icon: 'none' })
    return
  }
  if (trimmed.length > 100) {
    uni.showToast({ title: '昵称最多 100 个字符', icon: 'none' })
    return
  }
  if (trimmed === userInfo.value.nickname) {
    editingNickname.value = false
    nicknameDraft.value = ''
    return
  }

  savingNickname.value = true
  try {
    const updated = await updateMe({ nickname: trimmed })
    applyUpdatedUser(updated)
    editingNickname.value = false
    nicknameDraft.value = ''
    uni.showToast({ title: '昵称已更新', icon: 'none' })
  } catch (err) {
    uni.showToast({
      title: err instanceof Error ? err.message : '保存失败，请稍后重试',
      icon: 'none',
    })
  } finally {
    savingNickname.value = false
  }
}

async function saveAvatar(avatarUrl: string) {
  if (savingAvatar.value) return
  savingAvatar.value = true
  try {
    const updated = await updateMe({ avatar_url: avatarUrl })
    applyUpdatedUser(updated)
    uni.showToast({ title: '头像已更新', icon: 'none' })
  } catch (err) {
    uni.showToast({
      title: err instanceof Error ? err.message : '头像更新失败，请稍后重试',
      icon: 'none',
    })
  } finally {
    savingAvatar.value = false
  }
}

function handleChooseAvatar(event: { detail?: { avatarUrl?: string } }) {
  if (!isLoggedIn.value) return
  const avatarUrl = event?.detail?.avatarUrl
  if (!avatarUrl) return
  void saveAvatar(avatarUrl)
}
</script>

<template>
  <view class="page-root my-page" :class="themeClass">
    <view class="page-container my-content">
      <!-- 个人资料（登录态可编辑昵称；小程序端支持 chooseAvatar 更换头像） -->
      <view class="profile">
        <!-- #ifdef MP-WEIXIN -->
        <button
          v-if="isLoggedIn"
          class="profile__avatar profile__avatar-btn"
          open-type="chooseAvatar"
          :disabled="savingAvatar"
          @chooseavatar="handleChooseAvatar"
        >
          <image
            v-if="userInfo.avatar_url"
            class="profile__avatar-img"
            :src="userInfo.avatar_url"
            mode="aspectFill"
          />
          <text v-else class="profile__avatar-text">{{ avatarFallbackText }}</text>
        </button>
        <view v-else class="profile__avatar">
          <image
            v-if="userInfo.avatar_url"
            class="profile__avatar-img"
            :src="userInfo.avatar_url"
            mode="aspectFill"
          />
          <text v-else class="profile__avatar-text">{{ avatarFallbackText }}</text>
        </view>
        <!-- #endif -->
        <!-- #ifndef MP-WEIXIN -->
        <view class="profile__avatar">
          <image
            v-if="userInfo.avatar_url"
            class="profile__avatar-img"
            :src="userInfo.avatar_url"
            mode="aspectFill"
          />
          <text v-else class="profile__avatar-text">{{ avatarFallbackText }}</text>
        </view>
        <!-- #endif -->

        <view v-if="editingNickname" class="nickname-editor">
          <input
            class="nickname-input"
            type="nickname"
            :value="nicknameDraft"
            maxlength="100"
            placeholder="请输入昵称"
            :focus="editingNickname"
            confirm-type="done"
            @input="handleNicknameInput"
            @confirm="handleSaveNickname"
          />
          <view class="nickname-actions">
            <view class="nickname-action" @click="handleSaveNickname">
              <text>{{ savingNickname ? '保存中...' : '保存' }}</text>
            </view>
            <view class="nickname-action nickname-action--cancel" @click="cancelEditNickname">
              <text>取消</text>
            </view>
          </view>
        </view>
        <view
          v-else
          class="profile__name-row"
          :class="{ 'is-editable': isLoggedIn }"
          @click="startEditNickname"
        >
          <text class="profile__name">{{ nickname }}</text>
          <text v-if="isLoggedIn" class="profile__name-edit">✎</text>
        </view>
        <text class="profile__motto">每天闯关一点点，进步看得见</text>
      </view>

      <!-- 闯关统计（登录态服务端 / 游客态本地） -->
      <view class="stats-card">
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
      </view>

      <!-- 经验值 -->
      <view class="xp-card">
        <text class="xp-card__label">经验值</text>
        <xp-pill v-if="isLoggedIn" :label="userInfo.total_xp" />
        <view v-else class="guest-pill">
          <text>游客模式 · 不累计经验</text>
        </view>
      </view>

      <!-- 我的知识库入口占位 -->
      <view class="menu-card" @click="handleKnowledgeClick">
        <text class="menu-card__left">📚 我的知识库</text>
        <text class="menu-card__arrow">›</text>
      </view>

      <!-- 主题色切换 -->
      <view class="theme-card">
        <text class="theme-card__title">主题色</text>
        <view class="theme-options">
          <view
            v-for="option in themeOptions"
            :key="option.id"
            class="theme-option"
            :class="{ active: themeId === option.id }"
            @click="handleThemeSelect(option.id)"
          >
            <view
              class="theme-option__swatch"
              :style="{ background: option.previewGradient }"
            />
            <text class="theme-option__name">{{ option.name }}</text>
            <text v-if="themeId === option.id" class="theme-option__check">✓</text>
          </view>
        </view>
      </view>

      <!-- 闯关记录（登录态服务端分页 / 游客态本地） -->
      <view class="records-section">
        <text class="records-title">闯关记录</text>
        <view v-if="historyList.length === 0" class="empty-records">
          <text class="empty-records__text">暂无闯关记录，快去闯一关吧</text>
        </view>
        <view v-else class="record-list">
          <view
            v-for="item in historyList"
            :key="item.quizId"
            class="record-card"
            @click="handleRecordClick(item)"
          >
            <view class="record-card__main">
              <text class="record-card__title">{{ item.title }}</text>
              <text class="record-card__meta">
                {{ item.questionCount }} 题 · 正确率 {{ item.accuracy }}%
              </text>
            </view>
            <text class="record-card__arrow">›</text>
          </view>
          <view
            v-if="hasMore"
            class="load-more"
            :class="{ 'is-loading': loadingHistory }"
            @click="handleLoadMore"
          >
            <text>{{ loadingHistory ? '加载中...' : '加载更多' }}</text>
          </view>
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

.profile {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 24rpx 0 32rpx;
}

.profile__avatar {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 140rpx;
  height: 140rpx;
  margin-bottom: 18rpx;
  border-radius: 50%;
  border: 4rpx solid var(--color-surface);
  background-color: var(--color-primary-soft);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}

.profile__avatar-img {
  width: 100%;
  height: 100%;
}

.profile__avatar-btn {
  padding: 0;
  margin: 0;
  line-height: normal;
  border: 4rpx solid var(--color-surface);
  background-color: var(--color-primary-soft);
}

.profile__avatar-btn::after {
  border: none;
}

.profile__avatar-btn[disabled] {
  opacity: 0.7;
}

.profile__avatar-text {
  font-size: 52rpx;
  font-weight: 700;
  color: var(--color-primary);
}

.profile__name-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8rpx;
  margin-bottom: 8rpx;
  padding: 4rpx 16rpx;
  border-radius: var(--radius-pill);
}

.profile__name-row.is-editable {
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
}

.profile__name {
  font-size: 36rpx;
  font-weight: 700;
  color: var(--color-text);
  margin-bottom: 8rpx;
}

.profile__name-row .profile__name {
  margin-bottom: 0;
}

.profile__name-edit {
  font-size: 24rpx;
  color: var(--color-text-tertiary);
}

.nickname-editor {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 100%;
  margin-bottom: 8rpx;
}

.nickname-input {
  width: 380rpx;
  height: 68rpx;
  padding: 0 20rpx;
  border-radius: var(--radius-pill);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  font-size: 28rpx;
  color: var(--color-text);
  text-align: center;
  box-sizing: border-box;
}

.nickname-actions {
  display: flex;
  gap: 16rpx;
  margin-top: 12rpx;
}

.nickname-action {
  padding: 10rpx 28rpx;
  border-radius: var(--radius-pill);
  background: var(--color-primary-gradient);
  color: var(--color-on-primary);
  font-size: 24rpx;
}

.nickname-action--cancel {
  background: var(--color-surface-muted);
  color: var(--color-text-secondary);
  border: 2rpx solid var(--color-border);
}

.profile__motto {
  font-size: 24rpx;
  color: var(--color-text-tertiary);
}

.stats-card {
  display: flex;
  align-items: center;
  padding: 28rpx 12rpx;
  margin-bottom: 20rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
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
  margin-top: 8rpx;
  font-size: 22rpx;
  color: var(--color-text-secondary);
}

.xp-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 24rpx;
  margin-bottom: 20rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.xp-card__label {
  font-size: 28rpx;
  font-weight: 700;
  color: var(--color-text);
}

.menu-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 26rpx 24rpx;
  margin-bottom: 20rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.menu-card__left {
  font-size: 28rpx;
  font-weight: 600;
  color: var(--color-text);
}

.menu-card__arrow {
  font-size: 34rpx;
  line-height: 1;
  color: var(--color-text-tertiary);
}

.theme-card {
  padding: 24rpx;
  margin-bottom: 28rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.theme-card__title {
  display: block;
  margin-bottom: 16rpx;
  font-size: 28rpx;
  font-weight: 700;
  color: var(--color-text);
}

.theme-options {
  display: flex;
  gap: 16rpx;
}

.theme-option {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16rpx 12rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  color: var(--color-text-secondary);
}

.theme-option.active {
  border-color: var(--color-primary);
  background-color: var(--color-primary-soft);
  color: var(--color-primary);
  font-weight: 600;
}

.theme-option__swatch {
  width: 28rpx;
  height: 28rpx;
  margin-right: 10rpx;
  border-radius: 50%;
}

.theme-option__name {
  font-size: 26rpx;
}

.theme-option__check {
  margin-left: 8rpx;
  font-size: 24rpx;
  font-weight: 700;
}

.records-title {
  display: block;
  margin-bottom: 16rpx;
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
  gap: 16rpx;
}

.record-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 24rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.record-card__main {
  flex: 1;
  margin-right: 16rpx;
}

.record-card__title {
  display: block;
  font-size: 28rpx;
  font-weight: 700;
  line-height: 1.4;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.record-card__meta {
  display: block;
  margin-top: 8rpx;
  font-size: 23rpx;
  color: var(--color-text-tertiary);
}

.record-card__arrow {
  font-size: 32rpx;
  line-height: 1;
  color: var(--color-text-tertiary);
}

.load-more {
  padding: 20rpx 0;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  text-align: center;
  font-size: 26rpx;
  color: var(--color-primary);
}

.load-more.is-loading {
  opacity: 0.6;
}
</style>
