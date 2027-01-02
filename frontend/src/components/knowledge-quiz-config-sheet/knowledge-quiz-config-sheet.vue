<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Difficulty } from '../../services/modules/quiz'
import type { KnowledgeDocumentItem } from '../../services/modules/knowledge'

// 知识库出题配置底部弹层：题量、难度、联网补充资料、题目 AI 配图
const props = defineProps<{
  visible: boolean
  doc: KnowledgeDocumentItem | null
}>()

const emit = defineEmits<{
  (event: 'close'): void
  (
    event: 'confirm',
    config: {
      questionCount: number
      difficulty: Difficulty
      useWebSearch: boolean
      generateImages: boolean
    },
  ): void
}>()

const questionCountOptions = [3, 4, 5, 6, 7, 8, 9, 10]
const difficultyOptions: Array<{ value: Difficulty; label: string }> = [
  { value: 'easy', label: '简单' },
  { value: 'medium', label: '中等' },
  { value: 'hard', label: '困难' },
  { value: 'mixed', label: '混合' },
]

const configQuestionCount = ref(5)
const configDifficulty = ref<Difficulty>('mixed')
const configUseWebSearch = ref(false)
// 是否为题目生成 AI 配图（默认关闭；受每日生图额度限制）
const configGenerateImages = ref(false)

const configDifficultyLabel = computed(
  () =>
    difficultyOptions.find((item) => item.value === configDifficulty.value)
      ?.label ?? '混合',
)

watch(
  () => props.visible,
  (visible) => {
    if (!visible) return
    configQuestionCount.value = 5
    configDifficulty.value = 'mixed'
    configUseWebSearch.value = false
    configGenerateImages.value = false
  },
)

function handleQuestionCountConfirm(event: { value: string | number }) {
  const count = Number(event.value)
  if (questionCountOptions.includes(count)) configQuestionCount.value = count
}

function handleDifficultyConfirm(event: { value: string | number }) {
  const item = difficultyOptions.find((option) => option.value === event.value)
  if (item) configDifficulty.value = item.value
}

function handlePopupVisibleChange(visible: boolean) {
  if (!visible) emit('close')
}

function handleClose() {
  emit('close')
}

function handleConfirm() {
  emit('confirm', {
    questionCount: configQuestionCount.value,
    difficulty: configDifficulty.value,
    useWebSearch: configUseWebSearch.value,
    generateImages: configGenerateImages.value,
  })
}
</script>

<template>
  <wd-popup
    :model-value="visible"
    position="bottom"
    :z-index="1000"
    custom-class="config-popup"
    @update:model-value="handlePopupVisibleChange"
  >
    <view class="config-sheet">
      <view class="config-sheet__head">
        <text class="config-sheet__title">生成闯关题</text>
        <text class="config-sheet__doc">基于《{{ doc?.file_name }}》</text>
      </view>

      <view class="config-row">
        <text class="config-row__label">题目数量</text>
        <wd-picker
          :model-value="configQuestionCount"
          :columns="questionCountOptions"
          :z-index="1100"
          custom-class="config-picker-field"
          @confirm="handleQuestionCountConfirm"
        >
          <view class="config-picker">
            <text>{{ configQuestionCount }} 题</text>
            <wd-icon
              name="arrow-down"
              size="24rpx"
              color="var(--color-text-secondary)"
            />
          </view>
        </wd-picker>
      </view>

      <view class="config-row">
        <text class="config-row__label">难度</text>
        <wd-picker
          :model-value="configDifficulty"
          :columns="difficultyOptions"
          :z-index="1100"
          custom-class="config-picker-field"
          @confirm="handleDifficultyConfirm"
        >
          <view class="config-picker">
            <text>{{ configDifficultyLabel }}</text>
            <wd-icon
              name="arrow-down"
              size="24rpx"
              color="var(--color-text-secondary)"
            />
          </view>
        </wd-picker>
      </view>

      <view class="config-switch-row">
        <view class="config-switch-row__text">
          <text class="config-row__label">联网补充资料</text>
          <text class="config-switch-row__desc">
            默认仅基于知识库出题；开启后额外联网补充，与知识库冲突时以知识库为准
          </text>
        </view>
        <wd-switch
          v-model="configUseWebSearch"
          active-color="var(--color-primary)"
        />
      </view>

      <view class="config-switch-row">
        <view class="config-switch-row__text">
          <text class="config-row__label">为题目生成配图</text>
          <text class="config-switch-row__desc">
            开启后 AI 会为每道题生成配图（每日有额度限制）
          </text>
        </view>
        <wd-switch
          v-model="configGenerateImages"
          active-color="var(--color-primary)"
        />
      </view>

      <view class="config-sheet__actions">
        <wd-button
          round
          size="large"
          custom-class="config-btn config-btn--cancel"
          @click="handleClose"
        >
          取消
        </wd-button>
        <wd-button
          type="primary"
          round
          size="large"
          custom-class="config-btn config-btn--confirm"
          @click="handleConfirm"
        >
          开始生成
        </wd-button>
      </view>
    </view>
  </wd-popup>
</template>

<style lang="scss" scoped>
.config-sheet {
  box-sizing: border-box;
  padding: 32rpx 32rpx 48rpx;
  padding-bottom: calc(48rpx + constant(safe-area-inset-bottom));
  padding-bottom: calc(48rpx + env(safe-area-inset-bottom));
}

.config-sheet__head {
  margin-bottom: 24rpx;
}

.config-sheet__title {
  display: block;
  font-size: 34rpx;
  font-weight: 800;
  color: var(--color-text);
}

.config-sheet__doc {
  display: block;
  margin-top: 8rpx;
  font-size: 24rpx;
  color: var(--color-text-secondary);
  word-break: break-all;
}

.config-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 22rpx 0;
  border-bottom: 2rpx solid var(--color-border);
}

.config-row__label {
  font-size: 27rpx;
  font-weight: 600;
  color: var(--color-text);
}

.config-picker {
  display: flex;
  align-items: center;
  padding: 12rpx 24rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface-muted);
  color: var(--color-primary);
  font-size: 26rpx;
  font-weight: 600;
}

.config-switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 24rpx 0 8rpx;
}

.config-switch-row__text {
  flex: 1;
  padding-right: 20rpx;
}

.config-switch-row__desc {
  display: block;
  margin-top: 6rpx;
  font-size: 22rpx;
  line-height: 1.5;
  color: var(--color-text-secondary);
}

.config-sheet__actions {
  display: flex;
  margin-top: 28rpx;
}
</style>
