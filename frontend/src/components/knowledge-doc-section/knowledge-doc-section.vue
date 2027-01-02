<script setup lang="ts">
import type { KnowledgeDocumentItem } from '../../services/modules/knowledge'
import KnowledgeDocCard from '../knowledge-doc-card/knowledge-doc-card.vue'

// 知识库文档区域：未登录/加载中/失败/空态与文档卡片列表
defineProps<{
  loginReady: boolean
  isLoggedIn: boolean
  documents: KnowledgeDocumentItem[]
  loading: boolean
  error: string
  generating: boolean
  generatingDocId: string
  deletingDocId: string
}>()

const emit = defineEmits<{
  (event: 'reload'): void
  (event: 'generate', doc: KnowledgeDocumentItem): void
  (event: 'delete', doc: KnowledgeDocumentItem): void
}>()
</script>

<template>
  <view class="doc-section">
    <!-- 未登录 -->
    <wd-status-tip
      v-if="loginReady && !isLoggedIn"
      tip="登录后使用知识库"
      custom-class="kb-state-tip"
    >
      <template #image>
        <text class="state-emoji">🔒</text>
      </template>
      <template #bottom>
        <text class="state-desc">
          上传、解析与基于文档出题都需要先登录账号
        </text>
      </template>
    </wd-status-tip>

    <template v-else>
      <view class="section-head">
        <text class="section-title">我的文档</text>
        <text v-if="documents.length > 0" class="section-count">
          共 {{ documents.length }} 篇
        </text>
      </view>

      <!-- 加载中 -->
      <wd-status-tip
        v-if="loading && documents.length === 0"
        tip="正在加载文档列表..."
        custom-class="kb-state-tip"
      >
        <template #image>
          <wd-loading size="44rpx" color="var(--color-primary)" />
        </template>
      </wd-status-tip>

      <!-- 加载失败 -->
      <wd-status-tip
        v-else-if="error && documents.length === 0"
        tip="文档加载失败"
        custom-class="kb-state-tip"
      >
        <template #image>
          <text class="state-emoji">⚠️</text>
        </template>
        <template #bottom>
          <view class="state-bottom">
            <text class="state-desc">{{ error }}</text>
            <wd-button
              type="primary"
              plain
              round
              custom-class="kb-state-btn"
              @click="emit('reload')"
            >
              重新加载
            </wd-button>
          </view>
        </template>
      </wd-status-tip>

      <!-- 空态 -->
      <wd-status-tip
        v-else-if="documents.length === 0"
        tip="还没有上传文档"
        custom-class="kb-state-tip"
      >
        <template #image>
          <text class="state-emoji">📄</text>
        </template>
        <template #bottom>
          <text class="state-desc">
            上传一份学习资料，解析完成后即可基于它生成闯关题
          </text>
        </template>
      </wd-status-tip>

      <!-- 文档卡片列表 -->
      <view v-else class="doc-list">
        <knowledge-doc-card
          v-for="doc in documents"
          :key="doc.doc_id"
          :doc="doc"
          :generating="generating"
          :generating-doc-id="generatingDocId"
          :deleting-doc-id="deletingDocId"
          @generate="emit('generate', $event)"
          @delete="emit('delete', $event)"
        />
      </view>
    </template>
  </view>
</template>

<style lang="scss" scoped>
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16rpx;
}

.section-title {
  font-size: 30rpx;
  font-weight: 700;
  color: var(--color-text);
}

.section-count {
  font-size: 24rpx;
  color: var(--color-text-tertiary);
}

.state-emoji {
  font-size: 56rpx;
  line-height: 1;
}

.state-bottom {
  display: flex;
  flex-direction: column;
  align-items: center;
}

.state-desc {
  display: block;
  margin-top: 10rpx;
  font-size: 24rpx;
  line-height: 1.6;
  text-align: center;
  color: var(--color-text-secondary);
}
</style>
