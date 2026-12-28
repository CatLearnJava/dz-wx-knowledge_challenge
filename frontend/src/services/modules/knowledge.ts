/**
 * 知识库模块：文档上传、列表、状态查询与删除接口（均需小程序用户登录）。
 * 通用请求/上传封装在 services/api.ts，本文件只放知识库业务类型与请求函数。
 */

import { request, uploadFile } from '../api'

export type KnowledgeDocumentStatus = 'processing' | 'ready' | 'failed'

export interface KnowledgeUploadResponse {
  doc_id: string
  file_name: string
  status: KnowledgeDocumentStatus
}

export interface KnowledgeDocumentItem {
  doc_id: string
  file_name: string
  file_type: string
  file_size: number
  status: KnowledgeDocumentStatus
  chunk_count: number
  error_message: string | null
  created_at: string
}

export interface KnowledgeListResponse {
  items: KnowledgeDocumentItem[]
}

export interface KnowledgeStatusResponse {
  doc_id: string
  file_name: string
  status: KnowledgeDocumentStatus
  chunk_count: number
  error_message: string | null
}

/**
 * 上传知识库文档：multipart 字段名固定为 file。
 * 支持 pdf/docx/md/txt；上传成功后文档进入 processing，后台异步解析向量化。
 */
export function uploadKnowledgeDocument(options: {
  filePath: string
  file?: File
  /** 客户端原始文件名；小程序临时路径上传时避免展示成随机 temp 文件名 */
  fileName?: string
  name?: string
}): Promise<KnowledgeUploadResponse> {
  return uploadFile<KnowledgeUploadResponse>('/knowledge/documents', {
    filePath: options.filePath,
    file: options.file,
    name: 'file',
    formData: options.fileName ? { file_name: options.fileName } : undefined,
    timeout: 120000,
  })
}

/** 获取当前用户未过期的知识库文档列表（按创建时间倒序） */
export function getKnowledgeDocuments(): Promise<KnowledgeListResponse> {
  return request<KnowledgeListResponse>('/knowledge/documents', {
    method: 'GET',
    timeout: 15000,
  })
}

/** 轮询单个文档解析状态 */
export function getKnowledgeDocumentStatus(
  docId: string,
): Promise<KnowledgeStatusResponse> {
  return request<KnowledgeStatusResponse>(
    `/knowledge/documents/${encodeURIComponent(docId)}`,
    {
      method: 'GET',
      timeout: 10000,
    },
  )
}

/** 删除文档（后端会级联清理向量、本地文件与数据库记录） */
export function deleteKnowledgeDocument(docId: string): Promise<null> {
  return request<null>(
    `/knowledge/documents/${encodeURIComponent(docId)}`,
    {
      method: 'DELETE',
      timeout: 30000,
    },
  )
}
