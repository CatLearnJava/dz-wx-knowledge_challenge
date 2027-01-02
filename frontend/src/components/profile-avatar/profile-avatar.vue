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
</script>

<template>
  <view class="profile-avatar">
    <view
      class="profile-avatar__circle"
      :class="{ 'is-previewable': Boolean(userInfo.avatar_url) }"
      @click="handlePreviewAvatar"
    >
      <image
        v-if="userInfo.avatar_url"
        class="profile-avatar__img"
        :src="userInfo.avatar_url"
        mode="aspectFill"
      />
      <text v-else class="profile-avatar__text">{{ fallbackText }}</text>
    </view>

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
.profile-avatar {
  display: flex;
  flex-direction: column;
  align-items: center;
}

.profile-avatar__circle {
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

.profile-avatar__circle.is-previewable {
  cursor: pointer;
}

.profile-avatar__img {
  width: 100%;
  height: 100%;
}

.profile-avatar__text {
  font-size: 52rpx;
  font-weight: 700;
  color: var(--color-primary);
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
</style>
