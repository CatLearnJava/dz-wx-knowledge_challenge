<script setup lang="ts">
import { computed } from 'vue'
import type { HistoryCardItem } from '../../composables/useProfileHistory'

const props = defineProps<{
  item: HistoryCardItem
}>()

const emit = defineEmits<{
  (event: 'select', item: HistoryCardItem): void
}>()

const sourceColor = computed(() => {
  if (props.item.sourceType === 'knowledge') return '#1677ff'
  if (props.item.sourceType === 'knowledge_web') return '#7a3ff2'
  return 'var(--color-text-secondary)'
})

const sourceBgColor = computed(() => {
  if (props.item.sourceType === 'knowledge') return 'rgba(22, 119, 255, 0.12)'
  if (props.item.sourceType === 'knowledge_web') return 'rgba(122, 63, 242, 0.12)'
  return 'var(--color-surface-muted)'
})
</script>

<template>
  <view class="record-card" @click="emit('select', item)">
    <view class="record-card__main">
      <text class="record-card__title">{{ item.title }}</text>
      <text class="record-card__meta">
        <text v-if="item.dateLabel">{{ item.dateLabel }} · </text>{{ item.questionCount }} 题 · 正确率 {{ item.accuracy }}%
      </text>
    </view>
    <view class="record-card__side">
      <text class="record-card__arrow">›</text>
      <wd-tag
        round
        :color="sourceColor"
        :bg-color="sourceBgColor"
        custom-class="record-card__source"
      >
        {{ item.sourceLabel }}
      </wd-tag>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.record-card {
  display: flex;
  align-items: stretch;
  justify-content: space-between;
  padding: 24rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.record-card__main {
  flex: 1;
  min-width: 0;
  margin-right: 16rpx;
}

.record-card__title {
  display: block;
  font-size: 28rpx;
  font-weight: 700;
  line-height: 1.4;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.record-card__meta {
  display: block;
  margin-top: 8rpx;
  font-size: 23rpx;
  color: var(--color-text-tertiary);
}

.record-card__side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  justify-content: space-between;
  flex-shrink: 0;
  gap: 12rpx;
}

.record-card__arrow {
  font-size: 32rpx;
  line-height: 1;
  color: var(--color-text-tertiary);
}

:deep(.record-card__source) {
  height: auto;
  padding: 2rpx 12rpx;
  font-size: 20rpx;
  line-height: 1.6;
  white-space: nowrap;
}
</style>
