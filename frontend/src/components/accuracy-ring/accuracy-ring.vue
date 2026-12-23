<script setup lang="ts">
import { computed } from 'vue'
import { useTheme } from '../../composables/useTheme'

// 掌握度环形进度：wot-design-uni 的 wd-circle（canvas 绘制，H5/小程序通用）
const props = defineProps<{
  value: number
}>()

const { theme } = useTheme()

const normalizedValue = computed(() => {
  const num = Number.isFinite(props.value) ? props.value : 0
  return Math.min(100, Math.max(0, Math.round(num)))
})

const circleColor = computed(() => ({
  '0%': theme.value.ringGradient.start,
  '100%': theme.value.ringGradient.end,
}))

// 设计稿圆环约 88px（176rpx），按当前屏宽换算为 px 传给 canvas
const circleSize = Math.round(uni.upx2px(176))
const strokeWidth = Math.max(6, Math.round(uni.upx2px(16)))
</script>

<template>
  <view class="accuracy-ring">
    <wd-circle
      :model-value="normalizedValue"
      :size="circleSize"
      :stroke-width="strokeWidth"
      :color="circleColor"
      :layer-color="theme.ringTrackColor"
      :speed="30"
    >
      <text class="accuracy-ring__value">{{ normalizedValue }}%</text>
    </wd-circle>
  </view>
</template>

<style lang="scss" scoped>
.accuracy-ring {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.accuracy-ring__value {
  font-size: 40rpx;
  font-weight: 700;
  color: var(--color-primary);
  line-height: 1;
}
</style>
