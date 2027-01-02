<script setup lang="ts">
// 闯关页题目加载失败兜底
const emit = defineEmits<{
  (event: 'back'): void
}>()
</script>

<template>
  <wd-status-tip tip="题目加载失败" custom-class="quiz-empty-tip">
    <template #image>
      <wd-icon name="warning" size="120rpx" color="var(--color-text-tertiary)" />
    </template>
    <template #bottom>
      <wd-button
        type="primary"
        round
        size="large"
        custom-class="quiz-empty-btn"
        @click="emit('back')"
      >
        返回首页
      </wd-button>
    </template>
  </wd-status-tip>
</template>
