<script setup lang="ts">
import type { ThemeId, ThemeMeta } from '../../theme/themes'

defineProps<{
  themeId: ThemeId
  options: ThemeMeta[]
}>()

const emit = defineEmits<{
  (event: 'select', themeId: ThemeId): void
}>()

function handleThemeChange(value: string | number | boolean) {
  emit('select', value as ThemeId)
}
</script>

<template>
  <wd-card custom-class="theme-card">
    <template #title>
      <text class="theme-card__title">主题色</text>
    </template>
    <wd-radio-group
      :model-value="themeId"
      custom-class="theme-options"
      @update:model-value="handleThemeChange"
    >
      <wd-radio
        v-for="option in options"
        :key="option.id"
        :value="option.id"
        :custom-class="`theme-option ${themeId === option.id ? 'active' : ''}`"
        checked-color="var(--color-primary)"
      >
        <view class="theme-option__content">
          <view
            class="theme-option__swatch"
            :style="{ background: option.previewGradient }"
          />
          <text class="theme-option__name">{{ option.name }}</text>
          <wd-icon
            v-if="themeId === option.id"
            name="check"
            size="24rpx"
            color="var(--color-primary)"
            custom-class="theme-option__check"
          />
        </view>
      </wd-radio>
    </wd-radio-group>
  </wd-card>
</template>

<style lang="scss" scoped>
:deep(.theme-card) {
  padding: 32rpx 28rpx 36rpx;
  margin-bottom: 32rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

:deep(.theme-card .wd-card__title-content) {
  padding: 0;
}

:deep(.theme-card .wd-card__content) {
  color: inherit;
}

.theme-card__title {
  display: block;
  margin-bottom: 24rpx;
  font-size: 28rpx;
  font-weight: 700;
  color: var(--color-text);
}

:deep(.theme-options) {
  display: flex;
  gap: 16rpx;
}

:deep(.theme-option) {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24rpx 14rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  color: var(--color-text-secondary);
  margin-top: 0;
}

:deep(.theme-option .wd-radio__shape) {
  display: none !important;
}

:deep(.theme-option .wd-radio__label) {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
}

:deep(.theme-option.active) {
  border-color: var(--color-primary);
  background-color: var(--color-primary-soft);
  color: var(--color-primary);
  font-weight: 600;
}

.theme-option__content {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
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

:deep(.theme-option__check) {
  margin-left: 8rpx;
}
</style>
