<script setup lang="ts">
import type { ThemeId, ThemeMeta } from '../../theme/themes'

defineProps<{
  themeId: ThemeId
  options: ThemeMeta[]
}>()

const emit = defineEmits<{
  (event: 'select', themeId: ThemeId): void
}>()

function handleSelect(themeId: ThemeId) {
  emit('select', themeId)
}
</script>

<template>
  <view class="theme-card">
    <text class="theme-card__title">主题色</text>
    <view class="theme-options">
      <view
        v-for="option in options"
        :key="option.id"
        class="theme-option"
        :class="{ active: themeId === option.id }"
        @click="handleSelect(option.id)"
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
</template>

<style lang="scss" scoped>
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
</style>
