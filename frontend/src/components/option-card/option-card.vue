<script setup lang="ts">
export type OptionState = 'default' | 'selected' | 'correct' | 'wrong'

// 选项卡片：默认/已选/正确（绿）/错误（红）四种状态
const props = defineProps<{
  optionKey: string
  text: string
  state: OptionState
}>()

const emit = defineEmits<{
  (event: 'select', key: string): void
}>()

function handleClick() {
  emit('select', props.optionKey)
}
</script>

<template>
  <view class="option-card" :class="`is-${state}`" @click="handleClick">
    <view
      v-if="state === 'correct' || state === 'wrong'"
      class="option-card__mark"
      :class="state === 'correct' ? 'is-correct' : 'is-wrong'"
    >
      <text>{{ state === 'correct' ? '✓' : '✕' }}</text>
    </view>
    <text class="option-card__text">{{ optionKey }}. {{ text }}</text>
  </view>
</template>

<style lang="scss" scoped>
.option-card {
  display: flex;
  align-items: center;
  min-height: 96rpx;
  padding: 22rpx 24rpx;
  box-sizing: border-box;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  color: var(--color-text);
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.option-card.is-selected {
  border-color: var(--color-primary);
  background-color: var(--color-primary-soft);
}

.option-card.is-correct {
  border-color: var(--color-success-border);
  background-color: var(--color-success-soft);
}

.option-card.is-wrong {
  border-color: var(--color-danger-border);
  background-color: var(--color-danger-soft);
}

.option-card__mark {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 40rpx;
  height: 40rpx;
  margin-right: 14rpx;
  border-radius: 50%;
  color: var(--color-on-primary);
  font-size: 24rpx;
  font-weight: 700;
  line-height: 1;
}

.option-card__mark.is-correct {
  background-color: var(--color-success);
}

.option-card__mark.is-wrong {
  background-color: var(--color-danger);
}

.option-card__text {
  flex: 1;
  font-size: 28rpx;
  line-height: 1.55;
  word-break: break-word;
}

.option-card.is-correct .option-card__text {
  color: var(--color-success-text);
  font-weight: 600;
}

.option-card.is-wrong .option-card__text {
  color: var(--color-danger-text);
}
</style>
