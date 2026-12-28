<script setup lang="ts">
// 自绘底部导航：跟随主题 CSS 变量变色，页面切换使用 uni.reLaunch
type TabKey = 'index' | 'knowledge' | 'my'

withDefaults(defineProps<{ active: TabKey }>(), {})

const tabs: Array<{ key: TabKey; label: string; icon: string; url: string }> = [
  { key: 'index', label: '闯关', icon: '🏠', url: '/pages/index/index' },
  { key: 'knowledge', label: '知识库', icon: '📚', url: '/pages/knowledge/index' },
  { key: 'my', label: '我的', icon: '👤', url: '/pages/my/index' },
]

function handleTabClick(tab: { key: TabKey; url: string }, active: TabKey) {
  if (tab.key === active) {
    uni.pageScrollTo({ scrollTop: 0, duration: 0 })
    return
  }
  uni.reLaunch({ url: tab.url })
}
</script>

<template>
  <view class="app-tabbar">
    <view class="app-tabbar__inner">
      <view
        v-for="tab in tabs"
        :key="tab.key"
        class="app-tabbar__item"
        :class="{ 'is-active': active === tab.key }"
        @click="handleTabClick(tab, active)"
      >
        <text class="app-tabbar__icon">{{ tab.icon }}</text>
        <text class="app-tabbar__label">{{ tab.label }}</text>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.app-tabbar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 99;
  width: 100%;
  box-sizing: border-box;
  background-color: var(--color-tabbar-bg);
  border-top: 2rpx solid var(--color-tabbar-border);
  padding-bottom: constant(safe-area-inset-bottom);
  padding-bottom: env(safe-area-inset-bottom);
  box-shadow: var(--shadow-tabbar);
}

.app-tabbar__inner {
  display: flex;
  align-items: center;
  justify-content: space-around;
  width: 100%;
  /* 内容区约 50pt，加底部安全区后与 iOS 原生 TabBar（49pt + 安全区）高度接近 */
  height: 96rpx;
}

.app-tabbar__item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: var(--color-tabbar-inactive);
}

.app-tabbar__item.is-active {
  color: var(--color-tabbar-active);
}

.app-tabbar__icon {
  font-size: 36rpx;
  line-height: 1.1;
}

.app-tabbar__item:not(.is-active) .app-tabbar__icon {
  opacity: 0.62;
  filter: grayscale(1);
}

.app-tabbar__label {
  margin-top: 2rpx;
  font-size: 20rpx;
  font-weight: 500;
  line-height: 1.2;
}
</style>
