<script setup lang="ts">
import { computed, ref } from 'vue'
import { onHide, onShow, onUnload } from '@dcloudio/uni-app'
import { isLoggedIn } from '../../services/api'
import { waitForLogin } from '../../services/modules/auth'
import {
  createQuizTask,
  getQuizTaskStatus,
  type Difficulty,
  type QuizGenerateResponse,
  type QuizTaskStatusResponse,
} from '../../services/modules/quiz'
import {
  deleteKnowledgeDocument,
  getKnowledgeDocuments,
  uploadKnowledgeDocument,
  type KnowledgeDocumentItem,
} from '../../services/modules/knowledge'
import { useTheme } from '../../composables/useTheme'
import { useHistoryStore } from '../../stores/history'
import AppTabbar from '../../components/app-tabbar/app-tabbar.vue'

// 知识库页（知识库 tab）：上传/解析状态轮询/删除文档 + 基于文档发起异步闯关出题
interface PickedFile {
  path: string
  name: string
  size: number
  file?: File
}

interface KnowledgeQuizTask {
  taskId: string
  userInput: string
  questionCount: number
  difficulty: Difficulty
  docId: string
  fileName: string
  useWebSearch: boolean
  createdAt: number
}

const CURRENT_QUIZ_KEY = 'currentQuizData'
const ANSWER_RECORDS_KEY = 'currentAnswerRecords'
const CURRENT_QUIZ_SETTINGS_KEY = 'currentQuizSettings'
const CURRENT_QUIZ_TASK_KEY = 'currentKnowledgeQuizTask'

const SUPPORTED_EXTENSIONS = ['pdf', 'docx', 'md', 'txt']
const MAX_FILE_SIZE_MB = 10
const DOC_POLL_INTERVAL_MS = 2500
const POLL_INTERVALS_MS = [1000, 2000, 3000]
const POLL_TIMEOUT_MS = 200000
const MAX_POLL_FAILURES = 3
const LOADING_TIPS = [
  'AI 正在检索知识库资料',
  'AI 正在整理相关知识点',
  'AI 正在生成闯关题目',
]

const { themeClass, applyNativeTheme } = useTheme()
const historyStore = useHistoryStore()

const loginReady = ref(false)
const documents = ref<KnowledgeDocumentItem[]>([])
const documentsLoading = ref(false)
const documentsError = ref('')
const uploading = ref(false)
const deletingDocId = ref('')

const generating = ref(false)
const generatingDocId = ref('')
const generatingFileName = ref('')
const progressMessage = ref('')
const loadingTipIndex = ref(0)

const configVisible = ref(false)
const configDoc = ref<KnowledgeDocumentItem | null>(null)
const configQuestionCount = ref(5)
const configDifficulty = ref<Difficulty>('mixed')
const configUseWebSearch = ref(false)

const questionCountOptions = [3, 4, 5, 6, 7, 8, 9, 10]
const difficultyOptions: Array<{ value: Difficulty; label: string }> = [
  { value: 'easy', label: '简单' },
  { value: 'medium', label: '中等' },
  { value: 'hard', label: '困难' },
  { value: 'mixed', label: '混合' },
]

const generatingText = computed(
  () => progressMessage.value || LOADING_TIPS[loadingTipIndex.value] || LOADING_TIPS[0],
)
const readyCount = computed(
  () => documents.value.filter((doc) => doc.status === 'ready').length,
)
const configQuestionIndex = computed(() =>
  Math.max(0, questionCountOptions.indexOf(configQuestionCount.value)),
)
const configDifficultyIndex = computed(() =>
  Math.max(
    0,
    difficultyOptions.findIndex((item) => item.value === configDifficulty.value),
  ),
)

let runId = 0
let pageVisible = false
let visibleWaiters: Array<() => void> = []
let wakePollSleep: (() => void) | null = null
let loadingTipTimer: ReturnType<typeof setInterval> | null = null

let docPollTimer: ReturnType<typeof setTimeout> | null = null
let docPollRunId = 0

function markPageVisible() {
  pageVisible = true
  const waiters = visibleWaiters.splice(0)
  waiters.forEach((resolve) => resolve())
}

function waitForPageVisible(): Promise<void> {
  if (pageVisible) return Promise.resolve()
  return new Promise((resolve) => {
    visibleWaiters.push(resolve)
  })
}

function sleepWithWake(ms: number): Promise<void> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      if (wakePollSleep === resolve) wakePollSleep = null
      resolve()
    }, ms)
    wakePollSleep = () => {
      clearTimeout(timer)
      wakePollSleep = null
      resolve()
    }
  })
}

function wakePollSleepNow() {
  const wake = wakePollSleep
  wakePollSleep = null
  wake?.()
}

function startLoadingTips() {
  stopLoadingTipsTimer()
  loadingTipIndex.value = 0
  loadingTipTimer = setInterval(() => {
    loadingTipIndex.value = (loadingTipIndex.value + 1) % LOADING_TIPS.length
  }, 2500)
}

function stopLoadingTipsTimer() {
  if (loadingTipTimer) {
    clearInterval(loadingTipTimer)
    loadingTipTimer = null
  }
}

function stopLoadingTips() {
  stopLoadingTipsTimer()
  loadingTipIndex.value = 0
  progressMessage.value = ''
}

function showErrorToast(err: unknown, fallback: string) {
  uni.showToast({
    title: err instanceof Error ? err.message : fallback,
    icon: 'none',
    duration: 3000,
  })
}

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

function clearDocPollTimer() {
  docPollRunId += 1
  if (docPollTimer) {
    clearTimeout(docPollTimer)
    docPollTimer = null
  }
}

function scheduleDocPoll() {
  clearDocPollTimer()
  if (
    !pageVisible ||
    !isLoggedIn.value ||
    !documents.value.some((doc) => doc.status === 'processing')
  ) {
    return
  }
  const currentId = docPollRunId
  docPollTimer = setTimeout(async () => {
    docPollTimer = null
    if (!pageVisible || currentId !== docPollRunId) return
    await loadDocuments({ silent: true })
    if (pageVisible && currentId === docPollRunId) scheduleDocPoll()
  }, DOC_POLL_INTERVAL_MS)
}

async function loadDocuments(options: { silent?: boolean } = {}) {
  if (!isLoggedIn.value) {
    documents.value = []
    return
  }
  if (documentsLoading.value) return
  const silent = Boolean(options.silent)
  if (!silent) {
    documentsLoading.value = true
    documentsError.value = ''
  }
  try {
    const result = await getKnowledgeDocuments()
    documents.value = result.items
    documentsError.value = ''
    if (documents.value.some((doc) => doc.status === 'processing')) {
      scheduleDocPoll()
    } else {
      clearDocPollTimer()
    }
  } catch (err) {
    if (!silent) {
      documentsError.value =
        err instanceof Error ? err.message : '加载文档失败，请稍后重试'
    }
  } finally {
    if (!silent) documentsLoading.value = false
  }
}

async function initPageData() {
  applyNativeTheme()
  await waitForLogin()
  loginReady.value = true
  if (isLoggedIn.value) {
    await loadDocuments()
  } else {
    documents.value = []
    clearDocPollTimer()
  }
}

function isCancelError(err: unknown): boolean {
  const message =
    typeof err === 'string'
      ? err
      : ((err as { errMsg?: string } | null)?.errMsg || '')
  return message.toLowerCase().includes('cancel')
}

function chooseDocumentFile(): Promise<PickedFile | null> {
  return new Promise((resolve, reject) => {
    const onFail = (err: unknown) => {
      if (isCancelError(err)) {
        resolve(null)
        return
      }
      reject(new Error('选择文件失败，请重试'))
    }

    // #ifdef H5
    uni.chooseFile({
      count: 1,
      extension: ['.pdf', '.docx', '.md', '.txt'],
      success: (res) => {
        const raw = res.tempFiles as unknown
        const first = (Array.isArray(raw) ? raw[0] : raw) as
          | (File & { path?: string })
          | undefined
        if (!first) {
          resolve(null)
          return
        }
        resolve({
          path: first.path || '',
          file: first,
          name: first.name || 'document.txt',
          size: first.size || 0,
        })
      },
      fail: onFail,
    })
    // #endif

    // #ifdef MP-WEIXIN
    uni.chooseMessageFile({
      count: 1,
      type: 'file',
      extension: SUPPORTED_EXTENSIONS,
      success: (res) => {
        const first = res.tempFiles?.[0]
        if (!first) {
          resolve(null)
          return
        }
        const fallbackName = first.path.split(/[\\/]/).pop() || 'document.txt'
        resolve({
          path: first.path,
          name: first.name || fallbackName,
          size: first.size || 0,
        })
      },
      fail: onFail,
    })
    // #endif
  })
}

async function handleUploadClick() {
  if (uploading.value) return
  if (!isLoggedIn.value) {
    uni.showToast({ title: '请先登录后上传文档', icon: 'none' })
    return
  }
  try {
    const picked = await chooseDocumentFile()
    if (!picked) return
    const ext = picked.name.split('.').pop()?.toLowerCase() || ''
    if (!SUPPORTED_EXTENSIONS.includes(ext)) {
      uni.showToast({
        title: `不支持的文件格式：${ext || '未知'}，仅支持 PDF/Word/Markdown/文本文件`,
        icon: 'none',
        duration: 3000,
      })
      return
    }
    if (picked.size <= 0) {
      uni.showToast({ title: '文件内容为空，请重新选择文件', icon: 'none' })
      return
    }
    if (picked.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
      uni.showToast({
        title: `文件大小超过限制（最大 ${MAX_FILE_SIZE_MB}MB）`,
        icon: 'none',
      })
      return
    }

    uploading.value = true
    try {
      await uploadKnowledgeDocument({
        filePath: picked.path,
        file: picked.file,
        fileName: picked.name,
        name: 'file',
      })
      uni.showToast({ title: '上传成功，正在解析文档', icon: 'none' })
      await loadDocuments({ silent: true })
      scheduleDocPoll()
    } finally {
      uploading.value = false
    }
  } catch (err) {
    showErrorToast(err, '上传失败，请稍后重试')
  }
}

function handleDeleteClick(doc: KnowledgeDocumentItem) {
  if (deletingDocId.value) return
  if (generating.value && generatingDocId.value === doc.doc_id) {
    uni.showToast({ title: '该文档正在用于出题，请稍后再删除', icon: 'none' })
    return
  }
  uni.showModal({
    title: '删除文档',
    content: `确定删除《${doc.file_name}》吗？删除后文档与解析结果将从知识库移除。`,
    confirmText: '删除',
    confirmColor: '#dc4b43',
    success: (res) => {
      if (!res.confirm) return
      void performDeleteDocument(doc)
    },
  })
}

async function performDeleteDocument(doc: KnowledgeDocumentItem) {
  if (deletingDocId.value) return
  deletingDocId.value = doc.doc_id
  try {
    await deleteKnowledgeDocument(doc.doc_id)
    documents.value = documents.value.filter((item) => item.doc_id !== doc.doc_id)
    if (documents.value.some((item) => item.status === 'processing')) {
      scheduleDocPoll()
    } else {
      clearDocPollTimer()
    }
    uni.showToast({ title: '文档已删除', icon: 'none' })
  } catch (err) {
    showErrorToast(err, '删除失败，请稍后重试')
  } finally {
    deletingDocId.value = ''
  }
}

function openQuizConfig(doc: KnowledgeDocumentItem) {
  if (generating.value) {
    uni.showToast({ title: '已有题目正在生成，请稍候', icon: 'none' })
    return
  }
  if (!isLoggedIn.value) {
    uni.showToast({ title: '请先登录后使用知识库出题', icon: 'none' })
    return
  }
  if (doc.status !== 'ready') {
    uni.showToast({ title: '文档解析完成后才能开始闯关', icon: 'none' })
    return
  }
  configDoc.value = doc
  configQuestionCount.value = 5
  configDifficulty.value = 'mixed'
  configUseWebSearch.value = false
  configVisible.value = true
}

function closeQuizConfig() {
  configVisible.value = false
  configDoc.value = null
}

function handleQuestionCountChange(event: { detail?: { value?: number | string } }) {
  const index = Number(event?.detail?.value ?? 0)
  const next = questionCountOptions[index]
  if (next) configQuestionCount.value = next
}

function handleDifficultyChange(event: { detail?: { value?: number | string } }) {
  const index = Number(event?.detail?.value ?? 0)
  const next = difficultyOptions[index]
  if (next) configDifficulty.value = next.value
}

function handleWebSearchChange(event: Event) {
  const detail = (event as unknown as { detail?: { value?: boolean } }).detail
  configUseWebSearch.value = Boolean(detail?.value)
}

function persistActiveTask(task: KnowledgeQuizTask) {
  try {
    uni.setStorageSync(CURRENT_QUIZ_TASK_KEY, JSON.stringify(task))
  } catch {
    // 本地缓存失败不影响本次内存轮询
  }
}

function clearActiveTask() {
  try {
    uni.removeStorageSync(CURRENT_QUIZ_TASK_KEY)
  } catch {
    // ignore
  }
}

function readStoredTask(): KnowledgeQuizTask | null {
  try {
    const raw = uni.getStorageSync(CURRENT_QUIZ_TASK_KEY)
    if (!raw) return null
    const parsed = JSON.parse(String(raw)) as Partial<KnowledgeQuizTask>
    if (
      !parsed ||
      typeof parsed.taskId !== 'string' ||
      typeof parsed.createdAt !== 'number' ||
      typeof parsed.docId !== 'string'
    ) {
      return null
    }
    if (Date.now() - parsed.createdAt > 5 * 60 * 1000) {
      uni.removeStorageSync(CURRENT_QUIZ_TASK_KEY)
      return null
    }
    return {
      taskId: parsed.taskId,
      userInput: String(parsed.userInput || ''),
      questionCount: Number(parsed.questionCount || 5),
      difficulty: (parsed.difficulty as Difficulty) || 'mixed',
      docId: parsed.docId,
      fileName: String(parsed.fileName || ''),
      useWebSearch: Boolean(parsed.useWebSearch),
      createdAt: parsed.createdAt,
    }
  } catch {
    try {
      uni.removeStorageSync(CURRENT_QUIZ_TASK_KEY)
    } catch {
      // ignore
    }
    return null
  }
}

function enterQuizPage(result: QuizGenerateResponse, task: KnowledgeQuizTask) {
  clearActiveTask()
  try {
    uni.removeStorageSync(ANSWER_RECORDS_KEY)
    uni.setStorageSync(CURRENT_QUIZ_KEY, JSON.stringify(result))
    uni.setStorageSync(
      CURRENT_QUIZ_SETTINGS_KEY,
      JSON.stringify({
        userInput: task.userInput,
        questionCount: task.questionCount,
        difficulty: task.difficulty,
        docId: task.docId,
        docFileName: task.fileName,
        useWebSearch: task.useWebSearch,
        sourceType: task.useWebSearch ? 'knowledge_web' : 'knowledge',
      }),
    )
  } catch {
    // 缓存失败时 quiz 页会按无数据兜底提示
  }
  historyStore.invalidate()
  uni.navigateTo({ url: '/pages/quiz/index' })
}

async function pollQuizTask(
  task: KnowledgeQuizTask,
  currentRunId: number,
): Promise<QuizGenerateResponse | null> {
  const startedAt = Date.now()
  let attempt = 0
  let failures = 0
  while (true) {
    await waitForPageVisible()
    if (currentRunId !== runId) return null
    if (Date.now() - startedAt >= POLL_TIMEOUT_MS) {
      throw new Error('出题超时，请稍后在「我的」查看或重试')
    }
    const waitMs = POLL_INTERVALS_MS[Math.min(attempt, POLL_INTERVALS_MS.length - 1)]
    attempt += 1
    await sleepWithWake(waitMs)
    await waitForPageVisible()
    if (currentRunId !== runId) return null

    let status: QuizTaskStatusResponse
    try {
      status = await getQuizTaskStatus(task.taskId)
      failures = 0
    } catch (err) {
      failures += 1
      if (failures >= MAX_POLL_FAILURES) {
        throw err instanceof Error ? err : new Error('查询出题任务失败，请稍后重试')
      }
      continue
    }
    if (currentRunId !== runId) return null

    if (status.status === 'completed') {
      if (!status.result) {
        throw new Error('出题任务已完成但未返回题目数据，请重试')
      }
      progressMessage.value = ''
      return status.result
    }
    if (status.status === 'failed') {
      throw new Error(status.error_message || '出题失败，请稍后重试')
    }
    progressMessage.value = status.progress_message || ''
  }
}

async function continueWithTask(task: KnowledgeQuizTask, currentRunId: number) {
  try {
    const result = await pollQuizTask(task, currentRunId)
    if (currentRunId !== runId || !result) return
    enterQuizPage(result, task)
  } catch (err) {
    if (currentRunId !== runId) return
    clearActiveTask()
    showErrorToast(err, '出题失败，请稍后重试')
  } finally {
    if (currentRunId === runId) {
      stopLoadingTips()
      generating.value = false
      generatingDocId.value = ''
      generatingFileName.value = ''
    }
  }
}

function resumeStoredTaskIfNeeded() {
  if (generating.value) return
  const stored = readStoredTask()
  if (!stored) return
  generating.value = true
  generatingDocId.value = stored.docId
  generatingFileName.value = stored.fileName
  progressMessage.value = ''
  const currentRunId = ++runId
  startLoadingTips()
  void continueWithTask(stored, currentRunId)
}

async function handleConfirmGenerate() {
  const doc = configDoc.value
  if (!doc || generating.value) return
  if (!isLoggedIn.value) {
    uni.showToast({ title: '使用知识库出题需要先登录', icon: 'none' })
    return
  }

  const userInput = `请基于我上传的知识库文档《${doc.file_name}》生成一套闯关题`
  const questionCount = configQuestionCount.value
  const difficulty = configDifficulty.value
  const useWebSearch = configUseWebSearch.value
  const currentRunId = ++runId

  configVisible.value = false
  configDoc.value = null
  generating.value = true
  generatingDocId.value = doc.doc_id
  generatingFileName.value = doc.file_name
  progressMessage.value = ''
  startLoadingTips()

  try {
    await waitForLogin()
    if (currentRunId !== runId) return
    if (!isLoggedIn.value) {
      throw new Error('使用知识库出题需要先登录')
    }
    const created = await createQuizTask(userInput, questionCount, difficulty, {
      docId: doc.doc_id,
      useWebSearch,
    })
    if (currentRunId !== runId) return
    const task: KnowledgeQuizTask = {
      taskId: created.task_id,
      userInput,
      questionCount,
      difficulty,
      docId: doc.doc_id,
      fileName: doc.file_name,
      useWebSearch,
      createdAt: Date.now(),
    }
    persistActiveTask(task)
    await continueWithTask(task, currentRunId)
  } catch (err) {
    if (currentRunId !== runId) return
    clearActiveTask()
    stopLoadingTips()
    generating.value = false
    generatingDocId.value = ''
    generatingFileName.value = ''
    showErrorToast(err, '创建出题任务失败，请稍后重试')
  }
}

function pauseActiveFlow() {
  pageVisible = false
  stopLoadingTipsTimer()
  wakePollSleepNow()
  clearDocPollTimer()
}

function cancelActiveFlowForUnload() {
  pageVisible = false
  runId += 1
  wakePollSleepNow()
  const waiters = visibleWaiters.splice(0)
  waiters.forEach((resolve) => resolve())
  stopLoadingTips()
  clearDocPollTimer()
  generating.value = false
  generatingDocId.value = ''
  generatingFileName.value = ''
}

onShow(() => {
  applyNativeTheme()
  markPageVisible()
  void initPageData()
  if (generating.value) {
    startLoadingTips()
  } else {
    resumeStoredTaskIfNeeded()
  }
})

onHide(() => {
  pauseActiveFlow()
})

onUnload(() => {
  cancelActiveFlowForUnload()
})
</script>

<template>
  <view class="page-root knowledge-page" :class="themeClass">
    <view class="page-container knowledge-content">
      <!-- 顶部标题 -->
      <view class="kb-header">
        <view>
          <text class="kb-header__title">知识库</text>
          <text class="kb-header__subtitle">
            上传学习资料，AI 基于文档出题；文档保留 7 天
          </text>
        </view>
        <view v-if="isLoggedIn && readyCount > 0" class="kb-header__count">
          <text class="kb-header__count-num">{{ readyCount }}</text>
          <text class="kb-header__count-label">篇可用</text>
        </view>
      </view>

      <!-- 生成中提示横幅 -->
      <view v-if="generating" class="generating-banner">
        <view class="generating-banner__spinner" />
        <view class="generating-banner__body">
          <text class="generating-banner__title">正在基于知识库生成闯关题</text>
          <text class="generating-banner__sub">{{ generatingText }}</text>
          <text v-if="generatingFileName" class="generating-banner__file">
            《{{ generatingFileName }}》
          </text>
        </view>
      </view>

      <!-- 上传卡片 -->
      <view class="upload-card">
        <view class="upload-card__top">
          <view class="upload-card__icon">
            <text>📚</text>
          </view>
          <view class="upload-card__text">
            <text class="upload-card__title">上传学习文档</text>
            <text class="upload-card__desc">
              支持 PDF / Word / Markdown / TXT，单文件不超过 {{ MAX_FILE_SIZE_MB }}MB，最多保留 10 篇
            </text>
          </view>
        </view>
        <button
          class="upload-btn"
          :disabled="!loginReady || !isLoggedIn || uploading || generating"
          :loading="uploading"
          @click="handleUploadClick"
        >
          <text>{{ uploading ? '上传中...' : '选择文件并上传' }}</text>
        </button>
      </view>

      <!-- 未登录提示 -->
      <view v-if="loginReady && !isLoggedIn" class="state-card">
        <text class="state-card__icon">🔒</text>
        <text class="state-card__title">登录后使用知识库</text>
        <text class="state-card__desc">上传、解析与基于文档出题都需要先登录账号</text>
      </view>

      <!-- 文档列表 -->
      <view v-else class="doc-section">
        <view class="section-head">
          <text class="section-title">我的文档</text>
          <text v-if="documents.length > 0" class="section-count">
            共 {{ documents.length }} 篇
          </text>
        </view>

        <!-- 加载中 -->
        <view v-if="documentsLoading && documents.length === 0" class="state-card">
          <view class="state-card__spinner" />
          <text class="state-card__desc">正在加载文档列表...</text>
        </view>

        <!-- 加载失败 -->
        <view v-else-if="documentsError && documents.length === 0" class="state-card">
          <text class="state-card__icon">⚠️</text>
          <text class="state-card__title">文档加载失败</text>
          <text class="state-card__desc">{{ documentsError }}</text>
          <button class="state-card__btn" @click="loadDocuments()">
            <text>重新加载</text>
          </button>
        </view>

        <!-- 空态 -->
        <view v-else-if="documents.length === 0" class="state-card">
          <text class="state-card__icon">📄</text>
          <text class="state-card__title">还没有上传文档</text>
          <text class="state-card__desc">
            上传一份学习资料，解析完成后即可基于它生成闯关题
          </text>
        </view>

        <!-- 文档卡片列表 -->
        <view v-else class="doc-list">
          <view
            v-for="doc in documents"
            :key="doc.doc_id"
            class="doc-card"
            :class="{ 'is-generating': generating && generatingDocId === doc.doc_id }"
          >
            <view class="doc-card__main">
              <view class="doc-card__icon">
                <text>{{ fileIcon(doc.file_type) }}</text>
              </view>
              <view class="doc-card__info">
                <text class="doc-card__name">{{ doc.file_name }}</text>
                <view class="doc-card__meta-row">
                  <text class="doc-card__type">{{ doc.file_type.toUpperCase() }}</text>
                  <text class="doc-card__dot">·</text>
                  <text class="doc-card__meta">{{ formatFileSize(doc.file_size) }}</text>
                  <text class="doc-card__dot">·</text>
                  <text class="doc-card__meta">{{ formatDate(doc.created_at) }}</text>
                </view>

                <!-- 状态区 -->
                <view v-if="doc.status === 'processing'" class="doc-status doc-status--processing">
                  <view class="doc-status__spinner" />
                  <text>文档解析中，请稍候...</text>
                </view>
                <view v-else-if="doc.status === 'ready'" class="doc-status doc-status--ready">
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
              <button
                class="action-btn action-btn--primary"
                :disabled="generating"
                @click="openQuizConfig(doc)"
              >
                <text>
                  {{
                    generating && generatingDocId === doc.doc_id
                      ? '生成中...'
                      : '开始闯关'
                  }}
                </text>
              </button>
              <button
                class="action-btn action-btn--ghost"
                :disabled="deletingDocId === doc.doc_id || (generating && generatingDocId === doc.doc_id)"
                @click="handleDeleteClick(doc)"
              >
                <text>{{ deletingDocId === doc.doc_id ? '删除中...' : '删除' }}</text>
              </button>
            </view>
            <view v-else class="doc-card__actions">
              <button
                class="action-btn action-btn--ghost"
                :disabled="deletingDocId === doc.doc_id"
                @click="handleDeleteClick(doc)"
              >
                <text>{{ deletingDocId === doc.doc_id ? '删除中...' : '删除文档' }}</text>
              </button>
            </view>
          </view>
        </view>
      </view>
    </view>

    <!-- 出题配置底部弹层 -->
    <view v-if="configVisible" class="sheet-mask" @click="closeQuizConfig">
      <view class="config-sheet" @click.stop>
        <view class="config-sheet__head">
          <text class="config-sheet__title">生成闯关题</text>
          <text class="config-sheet__doc">基于《{{ configDoc?.file_name }}》</text>
        </view>

        <view class="config-row">
          <text class="config-row__label">题目数量</text>
          <picker
            mode="selector"
            :range="questionCountOptions"
            :value="configQuestionIndex"
            @change="handleQuestionCountChange"
          >
            <view class="config-picker">
              <text>{{ configQuestionCount }} 题</text>
              <text class="config-picker__arrow">⌄</text>
            </view>
          </picker>
        </view>

        <view class="config-row">
          <text class="config-row__label">难度</text>
          <picker
            mode="selector"
            :range="difficultyOptions"
            range-key="label"
            :value="configDifficultyIndex"
            @change="handleDifficultyChange"
          >
            <view class="config-picker">
              <text>{{ difficultyOptions[configDifficultyIndex].label }}</text>
              <text class="config-picker__arrow">⌄</text>
            </view>
          </picker>
        </view>

        <view class="config-switch-row">
          <view class="config-switch-row__text">
            <text class="config-row__label">联网补充资料</text>
            <text class="config-switch-row__desc">
              默认仅基于知识库出题；开启后额外联网补充，与知识库冲突时以知识库为准
            </text>
          </view>
          <switch
            :checked="configUseWebSearch"
            color="#f06d2f"
            @change="handleWebSearchChange"
          />
        </view>

        <view class="config-sheet__actions">
          <button class="sheet-btn sheet-btn--cancel" @click="closeQuizConfig">
            <text>取消</text>
          </button>
          <button class="sheet-btn sheet-btn--confirm" @click="handleConfirmGenerate">
            <text>开始生成</text>
          </button>
        </view>
      </view>
    </view>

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

.kb-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 24rpx;
}

.kb-header__title {
  display: block;
  font-size: 44rpx;
  font-weight: 800;
  color: var(--color-text);
  line-height: 1.25;
}

.kb-header__subtitle {
  display: block;
  margin-top: 8rpx;
  font-size: 24rpx;
  color: var(--color-text-secondary);
  line-height: 1.5;
}

.kb-header__count {
  display: flex;
  flex-direction: column;
  align-items: center;
  flex-shrink: 0;
  padding: 12rpx 20rpx;
  border-radius: var(--radius-sm);
  border: 2rpx solid var(--color-primary-soft-border);
  background-color: var(--color-primary-soft);
}

.kb-header__count-num {
  font-size: 32rpx;
  font-weight: 800;
  color: var(--color-primary);
  line-height: 1.1;
}

.kb-header__count-label {
  margin-top: 4rpx;
  font-size: 20rpx;
  color: var(--color-text-secondary);
}

.generating-banner {
  display: flex;
  align-items: center;
  margin-bottom: 20rpx;
  padding: 20rpx 24rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-primary-soft-border);
  background-color: var(--color-primary-soft);
}

.generating-banner__spinner {
  flex-shrink: 0;
  width: 36rpx;
  height: 36rpx;
  margin-right: 18rpx;
  border-radius: 50%;
  border: 4rpx solid var(--color-primary-soft-border);
  border-top-color: var(--color-primary);
  animation: kb-spin 0.9s linear infinite;
}

.generating-banner__body {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
}

.generating-banner__title {
  font-size: 26rpx;
  font-weight: 700;
  color: var(--color-text);
}

.generating-banner__sub {
  margin-top: 6rpx;
  font-size: 24rpx;
  color: var(--color-primary);
  line-height: 1.4;
}

.generating-banner__file {
  margin-top: 4rpx;
  font-size: 22rpx;
  color: var(--color-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.upload-card {
  padding: 28rpx;
  margin-bottom: 28rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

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

.upload-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 84rpx;
  margin: 0;
  padding: 0;
  border: none;
  border-radius: 999rpx;
  background: var(--color-primary-gradient);
  color: var(--color-on-primary);
  font-size: 28rpx;
  font-weight: 700;
  line-height: 1;
}

.upload-btn::after {
  border: none;
}

.upload-btn[disabled] {
  opacity: 0.55;
  background: var(--color-primary-gradient);
  color: var(--color-on-primary);
}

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

.state-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 64rpx 36rpx;
  border-radius: var(--radius-card);
  border: 2rpx dashed var(--color-border-strong);
  background-color: var(--color-surface);
}

.state-card__icon {
  font-size: 56rpx;
  line-height: 1;
  margin-bottom: 18rpx;
}

.state-card__title {
  font-size: 30rpx;
  font-weight: 700;
  color: var(--color-text);
}

.state-card__desc {
  margin-top: 10rpx;
  font-size: 24rpx;
  line-height: 1.6;
  text-align: center;
  color: var(--color-text-secondary);
}

.state-card__spinner {
  width: 44rpx;
  height: 44rpx;
  margin-bottom: 16rpx;
  border-radius: 50%;
  border: 4rpx solid var(--color-border);
  border-top-color: var(--color-primary);
  animation: kb-spin 0.9s linear infinite;
}

.state-card__btn {
  margin-top: 24rpx;
  padding: 0 40rpx;
  height: 68rpx;
  line-height: 68rpx;
  border-radius: 999rpx;
  border: 2rpx solid var(--color-primary-soft-border);
  background-color: var(--color-primary-soft);
  color: var(--color-primary);
  font-size: 26rpx;
  font-weight: 600;
}

.state-card__btn::after {
  border: none;
}

.doc-card {
  padding: 24rpx;
  margin-bottom: 20rpx;
  border-radius: var(--radius-card);
  border: 2rpx solid var(--color-border);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.doc-card.is-generating {
  border-color: var(--color-primary);
  background-color: var(--color-primary-soft);
}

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

.doc-card__type {
  padding: 2rpx 10rpx;
  border-radius: 8rpx;
  background-color: var(--color-primary-soft);
  color: var(--color-primary);
  font-size: 20rpx;
  font-weight: 700;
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

.doc-status__spinner {
  width: 24rpx;
  height: 24rpx;
  margin-right: 10rpx;
  border-radius: 50%;
  border: 3rpx solid var(--color-primary-soft-border);
  border-top-color: var(--color-primary);
  animation: kb-spin 0.9s linear infinite;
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

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 64rpx;
  margin: 0 0 0 16rpx;
  padding: 0 32rpx;
  border-radius: 999rpx;
  font-size: 25rpx;
  font-weight: 600;
  line-height: 1;
}

.action-btn::after {
  border: none;
}

.action-btn--primary {
  border: none;
  background: var(--color-primary-gradient);
  color: var(--color-on-primary);
}

.action-btn--primary[disabled] {
  opacity: 0.55;
  background: var(--color-primary-gradient);
  color: var(--color-on-primary);
}

.action-btn--ghost {
  border: 2rpx solid var(--color-border-strong);
  background-color: transparent;
  color: var(--color-text-secondary);
}

.action-btn--ghost[disabled] {
  opacity: 0.5;
}

.sheet-mask {
  position: fixed;
  inset: 0;
  /* 高于底部导航 z-index: 99，避免 tabbar 盖住弹层与底部操作按钮 */
  z-index: 1000;
  display: flex;
  align-items: flex-end;
  background-color: rgba(20, 14, 8, 0.45);
}

.config-sheet {
  width: 100%;
  max-height: 86vh;
  overflow-y: auto;
  box-sizing: border-box;
  padding: 32rpx 32rpx 48rpx;
  padding-bottom: calc(48rpx + constant(safe-area-inset-bottom));
  padding-bottom: calc(48rpx + env(safe-area-inset-bottom));
  border-radius: 32rpx 32rpx 0 0;
  background-color: var(--color-surface);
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

.config-picker__arrow {
  margin-left: 8rpx;
  font-size: 22rpx;
  color: var(--color-text-secondary);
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

.sheet-btn {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  height: 84rpx;
  margin: 0;
  padding: 0;
  border-radius: 999rpx;
  font-size: 28rpx;
  font-weight: 700;
  line-height: 1;
}

.sheet-btn::after {
  border: none;
}

.sheet-btn--cancel {
  margin-right: 20rpx;
  border: 2rpx solid var(--color-border-strong);
  background-color: transparent;
  color: var(--color-text-secondary);
}

.sheet-btn--confirm {
  border: none;
  background: var(--color-primary-gradient);
  color: var(--color-on-primary);
}

@keyframes kb-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}
</style>
