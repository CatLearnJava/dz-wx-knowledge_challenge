/**
 * 出题模块：题目相关类型定义与 /quiz 接口请求。
 *
 * 何时调用：
 * - 极简入口页点击“生成题目”时调用 createQuizTask() + getQuizTaskStatus() 异步出题；
 * - 兼容保留同步出题 generateQuiz()；
 * - 入口页、闯关页通过导入本文件的类型获得题目与答题记录结构。
 */

import { request } from '../api'

export interface QuestionOption {
  key: string
  text: string
}

export type QuestionType = 'single' | 'multiple' | 'judge'
export type QuestionDifficulty = 'easy' | 'medium' | 'hard'
export type Difficulty = QuestionDifficulty | 'mixed'

export interface Question {
  id: string
  type: QuestionType
  stem: string
  options: QuestionOption[]
  answer: string[]
  explanation: string
  knowledge_point: string
  difficulty: QuestionDifficulty
  image_url?: string | null
  /** 开启配图但该题生图失败时为 true，前端展示默认失败占位图 */
  image_failed?: boolean
}

export interface QuizGenerateResponse {
  quiz_id: string
  title: string
  summary: string
  questions: Question[]
  image_notice: string | null
}

export interface AnswerRecord {
  question_id: string
  selected_answers: string[]
  is_correct: boolean
  duration_ms: number
}

export type QuizTaskStatus = 'pending' | 'running' | 'completed' | 'failed'

export interface QuizTaskCreateResponse {
  task_id: string
}

export interface QuizTaskStatusResponse {
  task_id: string
  status: QuizTaskStatus
  result: QuizGenerateResponse | null
  error_message: string | null
  /** 任务进行中的阶段提示（检索/搜索/降级/重试），仅 pending/running 可能有值 */
  progress_message?: string | null
}

export interface CreateQuizTaskOptions {
  /** 指定基于某篇知识库文档出题（需登录且文档 ready） */
  docId?: string
  /** 仅在 docId 非空时生效：知识库为主，是否额外联网搜索补充 */
  useWebSearch?: boolean
  /** 是否为每道题目生成 AI 配图（需登录，受每日生图额度限制） */
  generateImages?: boolean
}

/**
 * 何时调用：首页/知识库页点击“开始生成题目”后，先创建异步出题任务拿到 task_id。
 * 对齐后端 POST /api/v1/quiz/generate/async；该接口只建任务并立即返回。
 */
export function createQuizTask(
  userInput: string,
  questionCount = 5,
  difficulty: Difficulty = 'mixed',
  options: CreateQuizTaskOptions = {},
): Promise<QuizTaskCreateResponse> {
  const data: Record<string, unknown> = {
    user_input: userInput,
    question_count: questionCount,
    difficulty,
    generate_images: Boolean(options.generateImages),
  }
  if (options.docId) {
    data.doc_id = options.docId
    data.use_web_search = Boolean(options.useWebSearch)
  }
  return request<QuizTaskCreateResponse>('/quiz/generate/async', {
    method: 'POST',
    data,
    timeout: 30000,
  })
}

/**
 * 何时调用：创建异步任务后按间隔轮询任务状态，直到 completed 或 failed。
 * 对齐后端 GET /api/v1/quiz/task/{task_id}；只查询状态，不会重新触发任务。
 */
export function getQuizTaskStatus(
  taskId: string,
): Promise<QuizTaskStatusResponse> {
  return request<QuizTaskStatusResponse>(
    `/quiz/task/${encodeURIComponent(taskId)}`,
    {
      method: 'GET',
      timeout: 10000,
    },
  )
}

/**
 * 何时调用：保留的同步出题接口，对齐后端 POST /api/v1/quiz/generate；
 * 首页当前使用 createQuizTask + 轮询，避免长请求被小程序/网关掐断。
 * 开启配图会显著拉长耗时，调用方应优先走异步任务。
 */
export function generateQuiz(
  userInput: string,
  questionCount = 5,
  difficulty: Difficulty = 'mixed',
  generateImages = false,
): Promise<QuizGenerateResponse> {
  return request<QuizGenerateResponse>('/quiz/generate', {
    method: 'POST',
    data: {
      user_input: userInput,
      question_count: questionCount,
      difficulty,
      generate_images: generateImages,
    },
    timeout: 600000,
  })
}
