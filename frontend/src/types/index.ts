// ── Dataset search result ──

export interface DatasetHit {
  id: string
  source: string
  source_id: string
  title: string
  summary: string
  organism: string
  platform: string
  data_type: string
  n_samples: number
  n_genes: number
  diseases: string[]
  tissues: string[]
  cell_types: string[]
  study_type: string
  comparison: string
  has_expression: boolean
  has_clinical: boolean
  has_survival: boolean
  has_mutation: boolean
  gene_id_type: string
  standardization_level: number
  pool_status: string
  score: number
}

export interface SearchResultData {
  datasets: DatasetHit[]
  total_count: number
  query: string
}

// ── Stream events ──

export interface ChoiceOption {
  id: string
  title: string
  description?: string
  tags?: string[]
}

export interface UserChoiceData {
  question: string
  options: ChoiceOption[]
  allow_multiple: boolean
  selected?: string[]
}

export type StreamEvent =
  | { type: 'content_delta'; content: string }
  | { type: 'tool_start'; name: string; language: string }
  | { type: 'tool_end'; name: string; success: boolean }
  | { type: 'exec_output'; line: string }
  | { type: 'code_delta'; content: string }
  | { type: 'code_block'; code: string; language: string }
  | { type: 'file_ready'; path: string; name: string }
  | { type: 'error'; message: string }
  | { type: 'user_choice'; question: string; options: ChoiceOption[]; allow_multiple: boolean }
  | { type: 'search_result'; datasets: DatasetHit[]; total_count: number; query: string }

// ── Message segments ──

export interface ActionBlock {
  code: string
  language: string
  execLog: string[]
  success?: boolean
}

export type MessageSegment =
  | { type: 'text'; content: string }
  | { type: 'action'; block: ActionBlock }
  | { type: 'search'; data: SearchResultData }

// ── Messages ──

export interface FileAttachment {
  name: string
  size: number
  type: string
}

export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  segments: MessageSegment[]
  events: StreamEvent[]
  codeBlocks: { code: string; language: string }[]
  execLog: string[]
  outputFiles: string[]
  isExecuting: boolean
  executingLanguage: string | null
  timestamp: number
  choices?: UserChoiceData
  attachments?: FileAttachment[]
}

// ── Session ──

export interface SessionInfo {
  id: string
  title: string
  created_at: string
  updated_at: string
}

// ── Files ──

export interface OutputFile {
  name: string
  size_bytes: number
  modified_at: string
}

export interface DataPreview {
  type: 'table' | 'text' | 'error' | 'unsupported'
  columns?: string[]
  dtypes?: Record<string, string>
  shape?: number[]
  rows?: Record<string, unknown>[]
  content?: string
  total_lines?: number
  message?: string
}

// ── API ──

export interface SessionMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  created_at: string
  metadata?: Record<string, unknown>
}

export interface AuthResponse {
  token: string
  username: string
}

export interface UsageInfo {
  used: number
  limit: number
  remaining: number
  monthly_sessions?: number
  monthly_session_limit?: number
}

// ── Admin ──

export interface AdminUser {
  id: string
  username: string
  role: string
  status?: string
  created_at: string
  session_count?: number
  message_count?: number
}

export interface AdminSession {
  id: string
  user_id?: string
  username?: string
  title: string
  created_at: string
  updated_at: string
  message_count?: number
}

export interface AuditLog {
  id: number
  admin_id: string
  admin_username?: string
  action: string
  target_type: string
  target_id?: string
  target_username?: string
  detail: string
  created_at: string
}

// ── App state ──

export type ProcessingStatus = 'ready' | 'connecting' | 'processing' | 'error'

// ── Toast ──

export type ToastVariant = 'info' | 'success' | 'warning' | 'error'

export interface ToastItem {
  id: string
  message: string
  variant: ToastVariant
  duration?: number
}
