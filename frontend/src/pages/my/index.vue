<script setup lang="ts">
import { computed, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { onReachBottom, onShow } from '@dcloudio/uni-app'
import { isLoggedIn } from '../../services/api'
import { waitForLogin } from '../../services/modules/auth'
import {
  getQuizSourceLabel,
  type ServerHistoryItem,
} from '../../services/modules/history'
import type { QuizGenerationSettings } from '../../stores/history'
import { useTheme } from '../../composables/useTheme'
import { useUserStore } from '../../stores/user'
import { useHistoryStore } from '../../stores/history'
import type { ThemeId } from '../../theme/themes'
import AppTabbar from '../../components/app-tabbar/app-tabbar.vue'
import XpPill from '../../components/xp-pill/xp-pill.vue'

// “我的”页：用户资料 + 闯关统计/记录（登录态服务端、游客态本地）+ 主题色切换
interface HistoryCardItem {
  quizId: string
  title: string
  accuracy: number
  questionCount: number
  sourceType: string
  sourceLabel: string
  dateLabel: string
}

const { themeId, themeClass, themeOptions, setTheme, applyNativeTheme } = useTheme()
const userStore = useUserStore()
const { userInfo } = storeToRefs(userStore)
const historyStore = useHistoryStore()
const {
  localItems,
  myItems,
  myLoading,
  hasMore: storeHasMore,
} = storeToRefs(historyStore)

const editingNickname = ref(false)
const nicknameDraft = ref('')
const savingNickname = ref(false)
const savingAvatar = ref(false)
const avatarPreviewVisible = ref(false)
const avatarActionVisible = ref(false)

const AVATAR_MAX_SIZE_BYTES = 5 * 1024 * 1024
const AVATAR_ALLOWED_EXTENSIONS = ['jpg', 'jpeg', 'png', 'webp']
const AVATAR_ALLOWED_MIME_TYPES = [
  'image/jpeg',
  'image/jpg',
  'image/png',
  'image/webp',
]

const nickname = computed(() => userInfo.value.nickname || '学习者')
const avatarFallbackText = computed(() => nickname.value.slice(0, 1) || '学')

const historyList = computed<HistoryCardItem[]>(() => {
  if (isLoggedIn.value) return myItems.value.map(mapServerItem)
  return localItems.value.map((item) => {
    const sourceType = resolveLocalSourceType(item.settings)
    return {
      quizId: item.quizId,
      title: item.title,
      accuracy: item.accuracy,
      questionCount: item.questionCount,
      sourceType,
      sourceLabel: getQuizSourceLabel(sourceType),
      dateLabel: formatHistoryDate(item.completedAt),
    }
  })
})

const hasMore = computed(() => isLoggedIn.value && storeHasMore.value)
const loadingHistory = computed(() => myLoading.value)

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

function resolveLocalSourceType(settings?: QuizGenerationSettings): string {
  if (settings?.sourceType) return settings.sourceType
  if (settings?.docId) return settings.useWebSearch ? 'knowledge_web' : 'knowledge'
  if (settings?.userInput?.startsWith('请基于我上传的知识库文档《')) {
    return 'knowledge'
  }
  return 'web'
}

function formatHistoryDate(value: string | number): string {
  if (typeof value === 'number') {
    const date = new Date(value)
    if (Number.isNaN(date.getTime())) return ''
    const pad = (num: number) => String(num).padStart(2, '0')
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
  }
  const text = (value || '').trim()
  if (!text) return ''
  const matched = text.match(/^(\d{4}-\d{2}-\d{2})/)
  if (matched) return matched[1]
  const date = new Date(text)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (num: number) => String(num).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function mapServerItem(item: ServerHistoryItem): HistoryCardItem {
  const sourceType = item.source_type || 'web'
  return {
    quizId: item.quiz_id,
    title: item.title,
    accuracy: Math.round(item.accuracy),
    questionCount: item.question_count,
    sourceType,
    sourceLabel: getQuizSourceLabel(sourceType),
    dateLabel: formatHistoryDate(item.created_at),
  }
}

async function refreshHistory() {
  if (!isLoggedIn.value) return
  await waitForLogin()
  if (!isLoggedIn.value) return
  try {
    // Store 命中缓存时不重复请求；仅首次进入或历史失效后重新拉取
    await historyStore.loadMyFirstPage()
  } catch {
    // 登录态服务端请求失败：保留当前已有列表
  }
}

async function handleLoadMore() {
  if (!isLoggedIn.value || !hasMore.value || loadingHistory.value) return
  await historyStore.loadMyNextPage()
}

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
    await userStore.updateProfile({ nickname: trimmed })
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

function getFileExtension(path: string): string {
  const cleanPath = path.split('?')[0].split('#')[0]
  const dotIndex = cleanPath.lastIndexOf('.')
  return dotIndex >= 0 ? cleanPath.slice(dotIndex + 1).toLowerCase() : ''
}

function validateAvatarFile(
  filePath: string,
  size?: number,
  mimeType?: string,
): boolean {
  if (size !== undefined) {
    if (size <= 0) {
      uni.showToast({ title: '头像文件不能为空', icon: 'none' })
      return false
    }
    if (size > AVATAR_MAX_SIZE_BYTES) {
      uni.showToast({ title: '头像图片大小不能超过 5MB', icon: 'none' })
      return false
    }
  }
  const extension = getFileExtension(filePath)
  if (extension) {
    if (!AVATAR_ALLOWED_EXTENSIONS.includes(extension)) {
      uni.showToast({ title: '头像仅支持 JPG、PNG、WEBP 图片', icon: 'none' })
      return false
    }
    return true
  }
  const normalizedMime = (mimeType || '').toLowerCase()
  if (normalizedMime && !AVATAR_ALLOWED_MIME_TYPES.includes(normalizedMime)) {
    uni.showToast({ title: '头像仅支持 JPG、PNG、WEBP 图片', icon: 'none' })
    return false
  }
  return true
}

function getLocalFileSize(filePath: string): Promise<number | undefined> {
  return new Promise((resolve) => {
    try {
      const fs = uni.getFileSystemManager?.()
      if (!fs) {
        resolve(undefined)
        return
      }
      fs.getFileInfo({
        filePath,
        success: (res) => resolve(res.size),
        fail: () => resolve(undefined),
      })
    } catch {
      resolve(undefined)
    }
  })
}

async function saveAvatar(
  avatarUrl: string,
  fileInfo?: { size?: number; mimeType?: string },
) {
  if (savingAvatar.value) return
  const fileSize =
    fileInfo?.size !== undefined
      ? fileInfo.size
      : await getLocalFileSize(avatarUrl)
  if (!validateAvatarFile(avatarUrl, fileSize, fileInfo?.mimeType)) return

  savingAvatar.value = true
  uni.showLoading({ title: '头像上传中...', mask: true })
  try {
    // 小程序 chooseAvatar 返回的是临时文件路径，需上传后端转存 COS 得到永久地址
    await userStore.uploadAvatar({ filePath: avatarUrl })
    uni.hideLoading()
    avatarActionVisible.value = false
    avatarPreviewVisible.value = false
    uni.showToast({ title: '头像已更新', icon: 'none' })
  } catch (err) {
    uni.hideLoading()
    uni.showToast({
      title: err instanceof Error ? err.message : '头像更新失败，请稍后重试',
      icon: 'none',
    })
  } finally {
    savingAvatar.value = false
  }
}

function closeAvatarActions() {
  avatarActionVisible.value = false
}

function closeAvatarPreview() {
  avatarActionVisible.value = false
  avatarPreviewVisible.value = false
}

function openAvatarActions() {
  if (!isLoggedIn.value || savingAvatar.value) return
  avatarActionVisible.value = true
}

function handlePreviewAvatar() {
  const avatarUrl = userInfo.value.avatar_url
  if (!avatarUrl) {
    if (isLoggedIn.value) openAvatarActions()
    return
  }
  avatarActionVisible.value = false
  avatarPreviewVisible.value = true
}

function handleChooseAvatar(event: { detail?: { avatarUrl?: string } }) {
  if (!isLoggedIn.value) return
  const avatarUrl = event?.detail?.avatarUrl
  avatarActionVisible.value = false
  if (!avatarUrl) return
  void saveAvatar(avatarUrl)
}

function pickAvatarImage(sourceType: 'camera' | 'album') {
  if (!isLoggedIn.value || savingAvatar.value) return
  closeAvatarActions()
  uni.chooseImage({
    count: 1,
    sizeType: ['compressed'],
    sourceType: [sourceType],
    success: (res) => {
      const rawTempFiles = res.tempFiles as unknown
      const tempFile = (
        Array.isArray(rawTempFiles) ? rawTempFiles[0] : rawTempFiles
      ) as { path?: string; size?: number; type?: string } | undefined
      const filePath = res.tempFilePaths?.[0] || tempFile?.path
      if (!filePath) return
      void saveAvatar(filePath, {
        size: tempFile?.size,
        mimeType: tempFile?.type,
      })
    },
    fail: (err) => {
      const errMsg = (err as { errMsg?: string })?.errMsg || ''
      if (!errMsg.includes('cancel')) {
        uni.showToast({ title: '选择图片失败，请重试', icon: 'none' })
      }
    },
  })
}

function handleTakePhoto() {
  pickAvatarImage('camera')
}

function handleChooseFromAlbum() {
  pickAvatarImage('album')
}
</script>

<template>
  <view class="page-root my-page" :class="themeClass">
    <view class="page-container my-content">
      <!-- 个人资料（登录态可编辑昵称；点击头像可预览，小程序支持微信头像/相册选择） -->
      <view class="profile">
        <view
          class="profile__avatar"
          :class="{ 'is-previewable': Boolean(userInfo.avatar_url) }"
          @click="handlePreviewAvatar"
        >
          <image
            v-if="userInfo.avatar_url"
            class="profile__avatar-img"
            :src="userInfo.avatar_url"
            mode="aspectFill"
          />
          <text v-else class="profile__avatar-text">{{ avatarFallbackText }}</text>
        </view>

        <text v-if="isLoggedIn" class="profile__avatar-tip">
          点击头像可预览/更换 · 支持 JPG/PNG/WEBP，最大 5MB
        </text>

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
                <text v-if="item.dateLabel">{{ item.dateLabel }} · </text>{{ item.questionCount }} 题 · 正确率 {{ item.accuracy }}%
              </text>
            </view>
            <view class="record-card__side">
              <text class="record-card__arrow">›</text>
              <text
                class="record-card__source"
                :class="`record-card__source--${item.sourceType}`"
              >
                {{ item.sourceLabel }}
              </text>
            </view>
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

    <!-- 头像全屏预览：顶部返回 / 更多操作 -->
    <view
      v-if="avatarPreviewVisible"
      class="avatar-preview"
      @touchmove.stop.prevent
    >
      <view class="avatar-preview__topbar">
        <view class="avatar-preview__icon-btn" @click="closeAvatarPreview">
          <view class="avatar-preview__back-icon" />
        </view>
        <view
          v-if="isLoggedIn"
          class="avatar-preview__icon-btn"
          @click.stop="openAvatarActions"
        >
          <view class="avatar-preview__dots">
            <view class="avatar-preview__dot" />
            <view class="avatar-preview__dot" />
            <view class="avatar-preview__dot" />
          </view>
        </view>
      </view>
      <image
        class="avatar-preview__img"
        :src="userInfo.avatar_url"
        mode="aspectFit"
      />
    </view>

    <!-- 头像更换操作面板：拍照 / 相册 / 微信头像 -->
    <view
      v-if="avatarActionVisible"
      class="avatar-actions-mask"
      @touchmove.stop.prevent
      @click="closeAvatarActions"
    >
      <view class="avatar-actions-sheet" @click.stop>
        <view class="avatar-actions-sheet__group">
          <view class="avatar-actions-sheet__item" @click="handleTakePhoto">
            <text>拍照</text>
          </view>
          <view class="avatar-actions-sheet__item" @click="handleChooseFromAlbum">
            <text>从手机相册选择</text>
          </view>
          <!-- #ifdef MP-WEIXIN -->
          <button
            class="avatar-actions-sheet__item avatar-actions-sheet__btn"
            open-type="chooseAvatar"
            :disabled="savingAvatar"
            @chooseavatar="handleChooseAvatar"
          >
            <text>使用微信头像</text>
          </button>
          <!-- #endif -->
        </view>
        <view class="avatar-actions-sheet__cancel" @click="closeAvatarActions">
          <text>取消</text>
        </view>
      </view>
    </view>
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

.profile__avatar.is-previewable {
  cursor: pointer;
}

.profile__avatar-text {
  font-size: 52rpx;
  font-weight: 700;
  color: var(--color-primary);
}

.profile__avatar-tip {
  margin-bottom: 12rpx;
  font-size: 22rpx;
  color: var(--color-text-tertiary);
}

.avatar-preview {
  position: fixed;
  top: 0;
  right: 0;
  bottom: 0;
  left: 0;
  z-index: 2000;
  background-color: #000;
}

.avatar-preview__topbar {
  position: absolute;
  top: 0;
  right: 0;
  left: 0;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: calc(var(--status-bar-height) + 16rpx) 24rpx 16rpx;
}

.avatar-preview__icon-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 72rpx;
  height: 72rpx;
  border-radius: 50%;
  background-color: rgba(255, 255, 255, 0.16);
}

.avatar-preview__back-icon {
  width: 20rpx;
  height: 20rpx;
  margin-left: 8rpx;
  border-left: 4rpx solid #fff;
  border-bottom: 4rpx solid #fff;
  transform: rotate(45deg);
}

.avatar-preview__dots {
  display: flex;
  align-items: center;
  gap: 6rpx;
}

.avatar-preview__dot {
  width: 8rpx;
  height: 8rpx;
  border-radius: 50%;
  background-color: #fff;
}

.avatar-preview__img {
  width: 100%;
  height: 100%;
}

.avatar-actions-mask {
  position: fixed;
  top: 0;
  right: 0;
  bottom: 0;
  left: 0;
  z-index: 3000;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  background-color: rgba(0, 0, 0, 0.45);
}

.avatar-actions-sheet {
  padding: 0 16rpx calc(16rpx + env(safe-area-inset-bottom));
}

.avatar-actions-sheet__group {
  overflow: hidden;
  border-radius: 24rpx;
  background-color: var(--color-surface);
}

.avatar-actions-sheet__item {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 104rpx;
  border-bottom: 1rpx solid var(--color-border);
  background-color: var(--color-surface);
  color: var(--color-text);
  font-size: 32rpx;
}

.avatar-actions-sheet__item:last-child {
  border-bottom: none;
}

.avatar-actions-sheet__btn {
  width: 100%;
  margin: 0;
  padding: 0;
  line-height: normal;
  border-radius: 0;
}

.avatar-actions-sheet__btn::after {
  border: none;
}

.avatar-actions-sheet__btn[disabled] {
  opacity: 0.6;
}

.avatar-actions-sheet__cancel {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 104rpx;
  margin-top: 12rpx;
  border-radius: 24rpx;
  background-color: var(--color-surface);
  color: var(--color-text);
  font-size: 32rpx;
  font-weight: 600;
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
  align-items: stretch;
  justify-content: space-between;
  padding: 24rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.record-card__main {
  flex: 1;
  min-width: 0;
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

.record-card__side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  justify-content: space-between;
  flex-shrink: 0;
  gap: 12rpx;
}

.record-card__arrow {
  font-size: 32rpx;
  line-height: 1;
  color: var(--color-text-tertiary);
}

.record-card__source {
  padding: 2rpx 12rpx;
  border-radius: 999rpx;
  font-size: 20rpx;
  line-height: 1.6;
  color: var(--color-text-secondary, #666);
  background-color: var(--color-surface-soft, rgba(127, 127, 127, 0.12));
  white-space: nowrap;
}

.record-card__source--knowledge {
  color: #1677ff;
  background-color: rgba(22, 119, 255, 0.12);
}

.record-card__source--knowledge_web {
  color: #7a3ff2;
  background-color: rgba(122, 63, 242, 0.12);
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
