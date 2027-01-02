<script setup lang="ts">
import { computed } from 'vue'

// 报告页加载中/失败状态卡片
const props = withDefaults(
  defineProps<{
    emoji: string
    title: string
    desc?: string
    error?: boolean
    showRetry?: boolean
    showBack?: boolean
  }>(),
  { desc: '', error: false, showRetry: false, showBack: false },
)

const emit = defineEmits<{
  (event: 'retry'): void
  (event: 'back'): void
}>()

const tipClass = computed(
  () => `report-state-tip ${props.error ? 'is-error' : ''}`,
)
</script>

<template>
  <wd-status-tip :tip="title" :custom-class="tipClass">
    <template #image>
      <text class="state-emoji">{{ emoji }}</text>
    </template>
    <template #bottom>
      <text v-if="desc" class="state-desc">{{ desc }}</text>
      <view v-if="showRetry || showBack" class="state-actions">
        <wd-button
          v-if="showRetry"
          type="primary"
          block
          round
          size="large"
          custom-class="report-state-btn report-state-btn--primary"
          @click="emit('retry')"
        >
          重试
        </wd-button>
        <wd-button
          v-if="showBack"
          type="primary"
          plain
          block
          round
          size="large"
          custom-class="report-state-btn report-state-btn--secondary"
          @click="emit('back')"
        >
          返回首页
        </wd-button>
      </view>
    </template>
  </wd-status-tip>
</template>

<style lang="scss" scoped>
.state-emoji {
  font-size: 72rpx;
  line-height: 1;
}

.state-desc {
  display: block;
  margin-top: 14rpx;
  font-size: 26rpx;
  line-height: 1.6;
  color: var(--color-text-secondary);
  text-align: center;
}

.state-actions {
  display: flex;
  flex-direction: column;
  width: 100%;
}
</style>
