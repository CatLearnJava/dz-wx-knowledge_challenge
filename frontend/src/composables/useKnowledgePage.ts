import { computed, ref } from 'vue'
import { isLoggedIn } from '../services/api'
import { waitForLogin } from '../services/modules/auth'
import {
  createQuizTask,
  getQuizTaskStatus,
  type Difficulty,
  type QuizGenerateResponse,
  type QuizTaskStatusResponse,
} from '../services/modules/quiz'
import {
  deleteKnowledgeDocument,
  getKnowledgeDocuments,
  uploadKnowledgeDocument,
  type KnowledgeDocumentItem,
} from '../services/modules/knowledge'
import { useHistoryStore } from '../stores/history'

// 知识库页逻辑：文档列表/上传/删除/解析状态轮询 + 基于文档发起异步闯关出题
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
  generateImages: boolean
  createdAt: number
}

export interface KnowledgeQuizConfig {
  questionCount: number
  difficulty: Difficulty
  useWebSearch: boolean
  generateImages: boolean
}

const CURRENT_QUIZ_KEY = 'currentQuizData'
const ANSWER_RECORDS_KEY = 'currentAnswerRecords'
const CURRENT_QUIZ_SETTINGS_KEY = 'currentQuizSettings'
const CURRENT_QUIZ_TASK_KEY = 'currentKnowledgeQuizTask'

const SUPPORTED_EXTENSIONS = ['pdf', 'docx', 'md', 'txt']
const MAX_FILE_SIZE_MB = 10
const DOC_POLL_INTERVAL_MS = 2500
const POLL_INTERVALS_MS = [1000, 2000, 3000]
// 前端轮询总上限：后端异步任务超时 240s + 缓冲
const POLL_TIMEOUT_MS = 260000
const MAX_POLL_FAILURES = 3
const LOADING_TIPS = [
  'AI 正在检索知识库资料',
  'AI 正在整理相关知识点',
  'AI 正在生成闯关题目',
]

export function useKnowledgePage() {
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

  const generatingText = computed(
    () =>
      progressMessage.value ||
      LOADING_TIPS[loadingTipIndex.value] ||
      LOADING_TIPS[0],
  )
  const readyCount = computed(
    () => documents.value.filter((doc) => doc.status === 'ready').length,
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

  function handleReloadDocuments() {
    void loadDocuments()
  }

  async function initPageData() {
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
      documents.value = documents.value.filter(
        (item) => item.doc_id !== doc.doc_id,
      )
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
    configVisible.value = true
  }

  function closeQuizConfig() {
    configVisible.value = false
    configDoc.value = null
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
        generateImages: Boolean(parsed.generateImages),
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
          generateImages: task.generateImages,
          sourceType: task.useWebSearch ? 'knowledge_web' : 'knowledge',
        }),
      )
    } catch {
      // 缓存失败时 quiz 页会按无数据兜底提示
    }
    historyStore.invalidate()
    // 配图有提示（额度不足/部分配图等）时友好告知，不阻断闯关
    if (result.image_notice) {
      uni.showToast({
        title: result.image_notice,
        icon: 'none',
        duration: 3000,
      })
    }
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
      const waitMs =
        POLL_INTERVALS_MS[Math.min(attempt, POLL_INTERVALS_MS.length - 1)]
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
          throw err instanceof Error
            ? err
            : new Error('查询出题任务失败，请稍后重试')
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

  async function continueWithTask(
    task: KnowledgeQuizTask,
    currentRunId: number,
  ) {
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

  async function handleConfirmGenerate(config: KnowledgeQuizConfig) {
    const doc = configDoc.value
    if (!doc || generating.value) return
    if (!isLoggedIn.value) {
      uni.showToast({ title: '使用知识库出题需要先登录', icon: 'none' })
      return
    }

    const userInput = `请基于我上传的知识库文档《${doc.file_name}》生成一套闯关题`
    const questionCount = config.questionCount
    const difficulty = config.difficulty
    const useWebSearch = config.useWebSearch
    const generateImages = config.generateImages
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
      const created = await createQuizTask(
        userInput,
        questionCount,
        difficulty,
        {
          docId: doc.doc_id,
          useWebSearch,
          generateImages,
        },
      )
      if (currentRunId !== runId) return
      const task: KnowledgeQuizTask = {
        taskId: created.task_id,
        userInput,
        questionCount,
        difficulty,
        docId: doc.doc_id,
        fileName: doc.file_name,
        useWebSearch,
        generateImages,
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

  function handlePageShow() {
    markPageVisible()
    void initPageData()
    if (generating.value) {
      startLoadingTips()
    } else {
      resumeStoredTaskIfNeeded()
    }
  }

  function handlePageHide() {
    pauseActiveFlow()
  }

  function handlePageUnload() {
    cancelActiveFlowForUnload()
  }

  return {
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
  }
}
