<script setup lang="ts">
// XP 胶囊：首页 / 闯关页展示用户总经验值（带星标），报告页展示本次获得经验值（withStar=false）
withDefaults(
  defineProps<{
    label: string | number
    withStar?: boolean
  }>(),
  { withStar: true },
)
</script>

<template>
  <view class="xp-pill">
    <text class="xp-pill__value">{{ label }}</text>
    <text v-if="withStar" class="xp-pill__star">⭐</text>
  </view>
</template>

<style lang="scss" scoped>
.xp-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 52rpx;
  padding: 0 20rpx;
  border-radius: var(--radius-pill);
  background: var(--color-primary-gradient);
  box-shadow: var(--shadow-button);
  color: var(--color-on-primary);
}

.xp-pill__value {
  font-size: 26rpx;
  font-weight: 700;
  line-height: 1;
}

.xp-pill__star {
  margin-left: 6rpx;
  font-size: 22rpx;
  line-height: 1;
}
</style>
