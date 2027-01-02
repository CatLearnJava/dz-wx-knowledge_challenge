<script setup lang="ts">
import { computed } from 'vue'
import type { KnowledgeDocumentItem } from '../../services/modules/knowledge'

// 知识库单篇文档卡片：文件信息、解析状态与操作按钮
const props = defineProps<{
  doc: KnowledgeDocumentItem
  generating: boolean
  generatingDocId: string
  deletingDocId: string
}>()

const emit = defineEmits<{
  (event: 'generate', doc: KnowledgeDocumentItem): void
  (event: 'delete', doc: KnowledgeDocumentItem): void
}>()

const isGenerating = computed(
  () => props.generating && props.generatingDocId === props.doc.doc_id,
)
const isDeleting = computed(() => props.deletingDocId === props.doc.doc_id)
const cardClass = computed(
  () => `doc-card ${isGenerating.value ? 'is-generating' : ''}`,
)

function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

function formatDate(value: string): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value.slice(0, 10)
  const month = `${date.getMonth() + 1}`.padStart(2, '0')
  const day = `${date.getDate()}`.padStart(2, '0')
  return `${date.getFullYear()}-${month}-${day}`
}

function fileIcon(fileType: string): string {
  switch (fileType) {
    case 'pdf':
      return '📕'
    case 'docx':
      return '📘'
    case 'md':
      return '📝'
    default:
      return '📄'
  }
}
</script>

<template>
  <wd-card :custom-class="cardClass">
    <view class="doc-card__main">
      <view class="doc-card__icon">
        <text>{{ fileIcon(doc.file_type) }}</text>
      </view>
      <view class="doc-card__info">
        <text class="doc-card__name">{{ doc.file_name }}</text>
        <view class="doc-card__meta-row">
          <wd-tag
            round
            color="var(--color-primary)"
            bg-color="var(--color-primary-soft)"
            custom-class="doc-type-tag"
          >
            {{ doc.file_type.toUpperCase() }}
          </wd-tag>
          <text class="doc-card__dot">·</text>
          <text class="doc-card__meta">{{ formatFileSize(doc.file_size) }}</text>
          <text class="doc-card__dot">·</text>
          <text class="doc-card__meta">{{ formatDate(doc.created_at) }}</text>
        </view>

        <!-- 状态区 -->
        <view
          v-if="doc.status === 'processing'"
          class="doc-status doc-status--processing"
        >
          <wd-loading
            size="24rpx"
            color="var(--color-primary)"
            custom-class="doc-status__spinner"
          />
          <text>文档解析中，请稍候...</text>
        </view>
        <view
          v-else-if="doc.status === 'ready'"
          class="doc-status doc-status--ready"
        >
          <text>✓ 解析完成</text>
          <text class="doc-status__divider">·</text>
          <text>{{ doc.chunk_count }} 个知识片段</text>
        </view>
        <view v-else class="doc-status doc-status--failed">
          <text>✕ 解析失败：{{ doc.error_message || '请重新上传文档' }}</text>
        </view>
      </view>
    </view>

    <view v-if="doc.status === 'ready'" class="doc-card__actions">
      <wd-button
        type="primary"
        round
        size="small"
        :disabled="generating"
        custom-class="doc-action-btn doc-action-btn--primary"
        @click="emit('generate', doc)"
      >
        {{ isGenerating ? '生成中...' : '开始闯关' }}
      </wd-button>
      <wd-button
        plain
        round
        size="small"
        :disabled="isDeleting || isGenerating"
        custom-class="doc-action-btn doc-action-btn--ghost"
        @click="emit('delete', doc)"
      >
        {{ isDeleting ? '删除中...' : '删除' }}
      </wd-button>
    </view>
    <view v-else class="doc-card__actions">
      <wd-button
        plain
        round
        size="small"
        :disabled="isDeleting"
        custom-class="doc-action-btn doc-action-btn--ghost"
        @click="emit('delete', doc)"
      >
        {{ isDeleting ? '删除中...' : '删除文档' }}
      </wd-button>
    </view>
  </wd-card>
</template>

<style lang="scss" scoped>
.doc-card__main {
  display: flex;
  align-items: flex-start;
}

.doc-card__icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 76rpx;
  height: 76rpx;
  margin-right: 18rpx;
  border-radius: 20rpx;
  background-color: var(--color-surface-muted);
  font-size: 36rpx;
}

.doc-card__info {
  flex: 1;
  min-width: 0;
}

.doc-card__name {
  display: block;
  font-size: 28rpx;
  font-weight: 700;
  color: var(--color-text);
  line-height: 1.4;
  word-break: break-all;
}

.doc-card__meta-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  margin-top: 8rpx;
}

.doc-card__dot {
  margin: 0 8rpx;
  color: var(--color-text-tertiary);
  font-size: 20rpx;
}

.doc-card__meta {
  font-size: 22rpx;
  color: var(--color-text-tertiary);
}

.doc-status {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  margin-top: 12rpx;
  font-size: 23rpx;
  line-height: 1.5;
}

.doc-status--processing {
  color: var(--color-primary);
}

.doc-status--ready {
  color: var(--color-success-text);
}

.doc-status--failed {
  color: var(--color-danger-text);
  word-break: break-all;
}

.doc-status__divider {
  margin: 0 8rpx;
  color: var(--color-text-tertiary);
}

.doc-card__actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  margin-top: 20rpx;
  padding-top: 18rpx;
  border-top: 2rpx solid var(--color-border);
}
</style>
