/**
 * 出题模块：题目相关类型定义与 /quiz 接口请求。
 *
 * 何时调用：
 * - 极简入口页点击“生成题目”时调用 generateQuiz()；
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

/**
 * 何时调用：极简入口页点击“生成题目”时调用。
 * 对齐后端 POST /api/v1/quiz/generate；MVP 不生成配图，固定 generate_images=false。
 */
export function generateQuiz(
  userInput: string,
  questionCount = 5,
  difficulty: Difficulty = 'mixed',
): Promise<QuizGenerateResponse> {
  return request<QuizGenerateResponse>('/quiz/generate', {
    method: 'POST',
    data: {
      user_input: userInput,
      question_count: questionCount,
      difficulty,
      generate_images: false,
    },
    timeout: 600000,
  })
}
