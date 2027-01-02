<script setup lang="ts">
import TipCard from '../tip-card/tip-card.vue'

// 首页学习小贴士列表
const TIPS = [
  { icon: '🎯', text: '每天坚持闯关一次，知识积累看得见' },
  { icon: '📝', text: '完成闯关后查看报告，重点复习薄弱知识点' },
  { icon: '⭐', text: '答对越多，经验值涨得越快哦' },
]
</script>

<template>
  <view class="tips-section">
    <text class="section-title">💡 学习小贴士</text>
    <tip-card
      v-for="(tip, index) in TIPS"
      :key="index"
      :icon="tip.icon"
      :text="tip.text"
    />
  </view>
</template>

<style lang="scss" scoped>
.tips-section {
  margin-top: 8rpx;
}

.section-title {
  display: block;
  margin-bottom: 18rpx;
  font-size: 30rpx;
  font-weight: 700;
  color: var(--color-text);
}
</style>
