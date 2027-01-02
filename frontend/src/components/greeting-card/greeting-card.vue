<script setup lang="ts">
import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { isLoggedIn } from '../../services/api'
import { useUserStore } from '../../stores/user'
import XpPill from '../xp-pill/xp-pill.vue'

// 首页顶部问候卡：展示头像、昵称与经验值；点击头像可全屏预览
const userStore = useUserStore()
const { userInfo } = storeToRefs(userStore)

const nickname = computed(() => userInfo.value.nickname || '学习者')
const avatarFallbackText = computed(() => nickname.value.slice(0, 1) || '学')

function handlePreviewAvatar() {
  const avatarUrl = userInfo.value.avatar_url
  if (!avatarUrl) return
  uni.previewImage({
    urls: [avatarUrl],
    current: avatarUrl,
  })
}
</script>

<template>
  <wd-card custom-class="greeting-card">
    <view class="greeting-bar">
      <view class="greeting-bar__left">
        <wd-avatar
          :src="userInfo.avatar_url"
          :text="userInfo.avatar_url ? '' : avatarFallbackText"
          size="56rpx"
          shape="round"
          bg-color="var(--color-primary-soft)"
          color="var(--color-primary)"
          custom-class="greeting-bar__avatar"
          @click="handlePreviewAvatar"
        />
        <text class="greeting-bar__hello">你好，{{ nickname }}</text>
      </view>
      <xp-pill v-if="isLoggedIn" :label="userInfo.total_xp" />
      <wd-tag
        v-else
        round
        color="var(--color-text-secondary)"
        bg-color="var(--color-surface-muted)"
        custom-class="greeting-bar__guest"
      >
        游客模式
      </wd-tag>
    </view>
  </wd-card>
</template>

<style lang="scss" scoped>
.greeting-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.greeting-bar__left {
  display: flex;
  align-items: center;
}

.greeting-bar__hello {
  font-size: 28rpx;
  color: var(--color-text);
  font-weight: 500;
}
</style>
