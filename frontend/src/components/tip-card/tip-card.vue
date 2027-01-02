<script setup lang="ts">
// 学习小贴士卡片
defineProps<{
  icon: string
  text: string
}>()
</script>

<template>
  <wd-notice-bar
    :text="text"
    :scrollable="false"
    wrapable
    color="var(--color-text-secondary)"
    background-color="var(--color-surface)"
    custom-class="tip-bar"
  >
    <template #prefix>
      <text class="tip-card__icon">{{ icon }}</text>
    </template>
  </wd-notice-bar>
</template>

<style lang="scss" scoped>
.tip-card__icon {
  margin-right: 14rpx;
  font-size: 34rpx;
  line-height: 1;
}
</style>
