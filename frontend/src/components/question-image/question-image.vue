<script setup lang="ts">
import { computed, ref } from 'vue'

// 题目配图展示：有图时可点击预览；生图失败（image_failed）或图片加载失败时展示默认失败占位图
const FAILED_PLACEHOLDER = '/static/image-gen-failed.png'

const props = withDefaults(
  defineProps<{
    src?: string | null
    failed?: boolean
  }>(),
  { src: '', failed: false },
)

const loadErrorUrl = ref('')
const imageUrl = computed(() => props.src ?? '')
const showRealImage = computed(
  () => Boolean(imageUrl.value) && loadErrorUrl.value !== imageUrl.value,
)
const showPlaceholder = computed(
  () => !showRealImage.value && (props.failed || Boolean(imageUrl.value)),
)

function handleImageError() {
  loadErrorUrl.value = imageUrl.value
}

function previewImage() {
  if (!showRealImage.value) return
  uni.previewImage({ urls: [imageUrl.value], current: imageUrl.value })
}
</script>

<template>
  <view v-if="showRealImage || showPlaceholder" class="question-image">
    <image
      v-if="showRealImage"
      class="question-image__img"
      :src="imageUrl"
      mode="aspectFit"
      @error="handleImageError"
      @click="previewImage"
    />
    <image
      v-else
      class="question-image__img"
      :src="FAILED_PLACEHOLDER"
      mode="aspectFit"
    />
  </view>
</template>

<style lang="scss" scoped>
.question-image {
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  overflow: hidden;
}

.question-image__img {
  display: block;
  width: 100%;
  height: 360rpx;
}
</style>
