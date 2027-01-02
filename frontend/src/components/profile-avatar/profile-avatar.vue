<script setup lang="ts">
import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { isLoggedIn } from '../../services/api'
import { useUserStore } from '../../stores/user'
import { useAvatarUpload } from '../../composables/useAvatarUpload'

const userStore = useUserStore()
const { userInfo } = storeToRefs(userStore)
const {
  savingAvatar,
  avatarPreviewVisible,
  avatarActionVisible,
  closeAvatarActions,
  closeAvatarPreview,
  openAvatarActions,
  handlePreviewAvatar,
  handleChooseAvatar,
  handleTakePhoto,
  handleChooseFromAlbum,
} = useAvatarUpload()

const fallbackText = computed(() => {
  const nickname = userInfo.value.nickname || '学习者'
  return nickname.slice(0, 1) || '学'
})

type AvatarSheetAction = {
  name: string
  openType?: 'chooseAvatar'
}

const avatarSheetActions: AvatarSheetAction[] = [
  { name: '拍照' },
  { name: '从手机相册选择' },
  { name: '使用微信头像', openType: 'chooseAvatar' },
]

function handleAvatarActionSelect(event: { index: number }) {
  const action = avatarSheetActions[event.index]
  // 微信头像依赖原生 button open-type="chooseAvatar" 触发，不能通过点击回调主动调用
  if (action?.openType) return
  closeAvatarActions()
  if (event.index === 0) handleTakePhoto()
  else if (event.index === 1) handleChooseFromAlbum()
}

</script>

<template>
  <view class="profile-avatar">
    <wd-avatar
      :src="userInfo.avatar_url"
      :text="userInfo.avatar_url ? '' : fallbackText"
      size="140rpx"
      shape="round"
      bg-color="var(--color-primary-soft)"
      color="var(--color-primary)"
      custom-class="profile-avatar__circle"
      @click="handlePreviewAvatar"
    />

    <text v-if="isLoggedIn" class="profile-avatar__tip">
      点击头像可预览/更换 · 支持 JPG/PNG/WEBP，最大 5MB
    </text>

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

    <!-- 头像更换操作面板：拍照 / 相册 / 微信头像（wot-design-uni wd-action-sheet） -->
    <wd-action-sheet
      v-model="avatarActionVisible"
      cancel-text="取消"
      :z-index="3000"
      @cancel="closeAvatarActions"
    >
      <wd-button
        v-for="(action, index) in avatarSheetActions"
        :key="action.name"
        custom-class="avatar-actions-sheet__item"
        type="text"
        block
        :open-type="action.openType"
        :disabled="savingAvatar"
        @click="handleAvatarActionSelect({ index })"
        @chooseavatar="handleChooseAvatar"
      >
        {{ action.name }}
      </wd-button>
    </wd-action-sheet>
  </view>
</template>

<style lang="scss" scoped>
.profile-avatar {
  display: flex;
  flex-direction: column;
  align-items: center;
}

.profile-avatar :deep(.profile-avatar__circle) {
  margin-bottom: 18rpx;
  border: 4rpx solid var(--color-surface);
  box-shadow: var(--shadow-card);
  cursor: pointer;
}

.profile-avatar__tip {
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

.profile-avatar :deep(.wd-button.avatar-actions-sheet__item) {
  width: 100%;
  height: var(--wot-action-sheet-action-height, 48px);
  margin: 0;
  padding: 0;
  border-radius: 0;
  background-color: var(--wot-action-sheet-bg, #fff);
  color: var(--wot-action-sheet-color, rgba(0, 0, 0, 0.85));
  font-size: var(--wot-action-sheet-fs, 16px);
  font-weight: var(--wot-action-sheet-weight, 500);
  line-height: var(--wot-action-sheet-action-height, 48px);
}

.profile-avatar :deep(.wd-button.avatar-actions-sheet__item .wd-button__text) {
  color: inherit;
  font-size: inherit;
  font-weight: inherit;
  line-height: 1;
}

.profile-avatar :deep(.wd-button.avatar-actions-sheet__item + .wd-button.avatar-actions-sheet__item) {
  border-top: 1px solid var(--wot-color-border-light, #e8e8e8);
}

.profile-avatar :deep(.wd-button.avatar-actions-sheet__item::after) {
  border: none;
}

.profile-avatar :deep(.wd-button.avatar-actions-sheet__item:not(.is-disabled):active) {
  background-color: var(--wot-action-sheet-active-color, #f5f5f5);
}

.profile-avatar :deep(.wd-action-sheet__cancel) {
  width: 100%;
  height: var(--wot-action-sheet-action-height, 48px);
  margin: 0;
  padding: 0;
  border-radius: 0;
  border-top: 1px solid var(--wot-color-border-light, #e8e8e8);
  background-color: var(--wot-action-sheet-bg, #fff);
  color: var(--wot-action-sheet-color, rgba(0, 0, 0, 0.85));
  font-size: var(--wot-action-sheet-fs, 16px);
  font-weight: var(--wot-action-sheet-weight, 500);
  line-height: var(--wot-action-sheet-action-height, 48px);
}
</style>
