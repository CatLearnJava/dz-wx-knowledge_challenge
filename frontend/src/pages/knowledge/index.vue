<script setup lang="ts">
import { onHide, onShow, onUnload } from '@dcloudio/uni-app'
import { isLoggedIn } from '../../services/api'
import { useTheme } from '../../composables/useTheme'
import { useKnowledgePage } from '../../composables/useKnowledgePage'
import AppTabbar from '../../components/app-tabbar/app-tabbar.vue'
import KnowledgeHeader from '../../components/knowledge-header/knowledge-header.vue'
import KnowledgeGeneratingBanner from '../../components/knowledge-generating-banner/knowledge-generating-banner.vue'
import KnowledgeUploadCard from '../../components/knowledge-upload-card/knowledge-upload-card.vue'
import KnowledgeDocSection from '../../components/knowledge-doc-section/knowledge-doc-section.vue'
import KnowledgeQuizConfigSheet from '../../components/knowledge-quiz-config-sheet/knowledge-quiz-config-sheet.vue'

// 知识库页（知识库 tab）：页面只负责模块编排；文档、上传、解析轮询与出题逻辑收敛到 composable
const { themeClass, applyNativeTheme } = useTheme()
const {
  loginReady,
  documents,
  documentsLoading,
  documentsError,
  uploading,
  deletingDocId,
  generating,
  generatingDocId,
  generatingFileName,
  generatingText,
  readyCount,
  configVisible,
  configDoc,
  handleReloadDocuments,
  handleUploadClick,
  handleDeleteClick,
  openQuizConfig,
  closeQuizConfig,
  handleConfirmGenerate,
  handlePageShow,
  handlePageHide,
  handlePageUnload,
} = useKnowledgePage()

onShow(() => {
  applyNativeTheme()
  handlePageShow()
})

onHide(() => {
  handlePageHide()
})

onUnload(() => {
  handlePageUnload()
})
</script>

<template>
  <view class="page-root knowledge-page" :class="themeClass">
    <view class="page-container knowledge-content">
      <knowledge-header :ready-count="readyCount" :is-logged-in="isLoggedIn" />

      <knowledge-generating-banner
        v-if="generating"
        :text="generatingText"
        :file-name="generatingFileName"
      />

      <knowledge-upload-card
        :disabled="!loginReady || !isLoggedIn || uploading || generating"
        :uploading="uploading"
        @upload="handleUploadClick"
      />

      <knowledge-doc-section
        :login-ready="loginReady"
        :is-logged-in="isLoggedIn"
        :documents="documents"
        :loading="documentsLoading"
        :error="documentsError"
        :generating="generating"
        :generating-doc-id="generatingDocId"
        :deleting-doc-id="deletingDocId"
        @reload="handleReloadDocuments"
        @generate="openQuizConfig"
        @delete="handleDeleteClick"
      />
    </view>

    <knowledge-quiz-config-sheet
      :visible="configVisible"
      :doc="configDoc"
      @close="closeQuizConfig"
      @confirm="handleConfirmGenerate"
    />

    <app-tabbar v-if="!configVisible" active="knowledge" />
  </view>
</template>

<style lang="scss" scoped>
.knowledge-page {
  min-height: 100vh;
}

.knowledge-content {
  padding-bottom: 150rpx;
}
</style>
