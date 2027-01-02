<script setup lang="ts">
// 知识库上传文档卡片
defineProps<{
  disabled: boolean
  uploading: boolean
}>()

const emit = defineEmits<{
  (event: 'upload'): void
}>()
</script>

<template>
  <wd-card custom-class="kb-upload-card">
    <view class="upload-card__top">
      <view class="upload-card__icon">
        <text>📚</text>
      </view>
      <view class="upload-card__text">
        <text class="upload-card__title">上传学习文档</text>
        <text class="upload-card__desc">
          支持 PDF / Word / Markdown / TXT，单文件不超过 10MB，最多保留 10 篇
        </text>
      </view>
    </view>
    <wd-button
      type="primary"
      block
      round
      size="large"
      :disabled="disabled"
      :loading="uploading"
      loading-color="#ffffff"
      custom-class="kb-upload-btn"
      @click="emit('upload')"
    >
      {{ uploading ? '上传中...' : '选择文件并上传' }}
    </wd-button>
  </wd-card>
</template>

<style lang="scss" scoped>
.upload-card__top {
  display: flex;
  align-items: flex-start;
  margin-bottom: 24rpx;
}

.upload-card__icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 84rpx;
  height: 84rpx;
  margin-right: 20rpx;
  border-radius: 24rpx;
  background-color: var(--color-primary-soft);
  font-size: 40rpx;
}

.upload-card__text {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
}

.upload-card__title {
  font-size: 30rpx;
  font-weight: 700;
  color: var(--color-text);
}

.upload-card__desc {
  margin-top: 8rpx;
  font-size: 23rpx;
  line-height: 1.5;
  color: var(--color-text-secondary);
}
</style>
