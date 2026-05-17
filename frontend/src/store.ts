import { create } from 'zustand'
import { devtools } from 'zustand/middleware'
import type { Message, StreamEvent, SessionInfo, ProcessingStatus, OutputFile, MessageSegment, ActionBlock, ChoiceOption, FileAttachment, DatasetHit, SearchResultData } from '@/types'
import { setAuthTokens, clearAuthTokens, getSavedToken, getSavedUsername } from '@/services/api'

const genId = () => typeof crypto !== 'undefined' && crypto.randomUUID
  ? crypto.randomUUID()
  : `msg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`

const DARK_KEY = 'dataminer-dark-mode'
const MAX_EXEC_LOG = 200

function parseRole(token: string | null): string | null {
  if (!token) return null
  try {
    const payload = JSON.parse(atob(token.split('.')[1]))
    return payload.role || null
  } catch { return null }
}

// ── Event handlers (pure functions → immutable updates) ──

function handleContentDelta(m: Message, content: string): Partial<{ currentMessage: Message }> {
  const segments = [...m.segments]
  const lastSeg = segments[segments.length - 1]
  if (lastSeg?.type === 'text') {
    segments[segments.length - 1] = { type: 'text', content: lastSeg.content + content }
  } else {
    segments.push({ type: 'text', content })
  }
  return { currentMessage: { ...m, content: m.content + content, segments } }
}

function handleToolStart(m: Message, language: string): Partial<{ currentMessage: Message }> {
  const block: ActionBlock = { code: '', language, execLog: [] }
  return {
    currentMessage: {
      ...m,
      isExecuting: true,
      executingLanguage: language,
      execLog: [],
      segments: [...m.segments, { type: 'action', block }],
    },
  }
}

function handleCodeDelta(m: Message, content: string): Partial<{ currentMessage: Message }> {
  const segments = [...m.segments]
  for (let i = segments.length - 1; i >= 0; i--) {
    const seg = segments[i]
    if (seg.type === 'action') {
      segments[i] = { type: 'action', block: { ...seg.block, code: seg.block.code + content } }
      break
    }
  }
  return { currentMessage: { ...m, segments } }
}

let execBuffer: string[] = []
let execFlushTimer: ReturnType<typeof setTimeout> | null = null

function flushExecBuffer(set: (fn: (s: any) => any) => void) {
  if (execBuffer.length === 0) return
  const lines = execBuffer
  execBuffer = []
  execFlushTimer = null

  set((s: any) => {
    if (!s.currentMessage) return s
    const m = s.currentMessage as Message
    let execLog = [...m.execLog, ...lines]
    if (execLog.length > MAX_EXEC_LOG) {
      execLog = execLog.slice(-MAX_EXEC_LOG)
    }
    const segments = [...m.segments]
    for (let i = segments.length - 1; i >= 0; i--) {
      const seg = segments[i]
      if (seg.type === 'action') {
        segments[i] = { type: 'action', block: { ...seg.block, execLog } }
        break
      }
    }
    return { currentMessage: { ...m, execLog, segments } }
  })
}

function scheduleExecFlush(line: string, storeSetter: (fn: (s: any) => any) => void): void {
  execBuffer.push(line)
  if (!execFlushTimer) {
    execFlushTimer = setTimeout(() => flushExecBuffer(storeSetter), 80)
  }
}

function handleCodeBlock(m: Message, code: string, language: string): Partial<{ currentMessage: Message }> {
  const segments = [...m.segments]
  for (let i = segments.length - 1; i >= 0; i--) {
    const seg = segments[i]
    if (seg.type === 'action') {
      segments[i] = { type: 'action', block: { ...seg.block, code, language } }
      break
    }
  }
  return {
    currentMessage: {
      ...m,
      codeBlocks: [...m.codeBlocks, { code, language }],
      segments,
    },
  }
}

function handleToolEnd(m: Message, success: boolean): Partial<{ currentMessage: Message }> {
  const segments = [...m.segments]
  for (let i = segments.length - 1; i >= 0; i--) {
    const seg = segments[i]
    if (seg.type === 'action') {
      segments[i] = { type: 'action', block: { ...seg.block, success, execLog: [...m.execLog] } }
      break
    }
  }
  return {
    currentMessage: {
      ...m,
      isExecuting: false,
      executingLanguage: null,
      execLog: [],
      segments,
    },
  }
}

function handleFileReady(m: Message, name: string): Partial<{ currentMessage: Message; panelOpen: boolean }> {
  return {
    currentMessage: { ...m, outputFiles: [...m.outputFiles, name] },
    panelOpen: true,
  }
}

function handleUserChoice(
  m: Message,
  question: string,
  options: ChoiceOption[],
  allow_multiple: boolean,
): Partial<{ currentMessage: Message }> {
  return {
    currentMessage: {
      ...m,
      choices: { question, options, allow_multiple },
    },
  }
}

function handleSearchResult(
  m: Message,
  datasets: DatasetHit[],
  total_count: number,
  query: string,
): Partial<{ currentMessage: Message }> {
  const data: SearchResultData = { datasets, total_count, query }
  return {
    currentMessage: {
      ...m,
      segments: [...m.segments, { type: 'search', data }],
    },
  }
}

function handleError(m: Message, message: string): Partial<{ currentMessage: Message; status: ProcessingStatus }> {
  return {
    currentMessage: {
      ...m,
      content: m.content + `\n\n**Error:** ${message}`,
      segments: [...m.segments, { type: 'text', content: `\n\n**Error:** ${message}` }],
    },
    status: 'error',
  }
}

// ── Store ──

interface AppStore {
  // Auth
  token: string | null
  username: string | null
  role: string | null
  login: (token: string, username: string) => void
  logout: () => void

  // UI
  sidebarOpen: boolean
  panelOpen: boolean
  sidebarWidth: number
  panelWidth: number
  darkMode: boolean
  isMobile: boolean
  showLoginModal: boolean
  toggleSidebar: () => void
  setSidebarOpen: (open: boolean) => void
  togglePanel: () => void
  setPanelOpen: (open: boolean) => void
  resizeSidebar: (delta: number) => void
  resizePanel: (delta: number) => void
  toggleDarkMode: () => void
  setIsMobile: (v: boolean) => void
  setShowLoginModal: (v: boolean) => void

  // Session
  sessionId: string | null
  sessions: SessionInfo[]
  setSessionId: (id: string | null) => void
  setSessions: (s: SessionInfo[]) => void

  // Messages
  messages: Message[]
  currentMessage: Message | null
  status: ProcessingStatus
  setMessages: (m: Message[]) => void
  clearMessages: () => void
  addUserMessage: (content: string, attachments?: FileAttachment[]) => void
  startAssistantMessage: () => void
  appendEvent: (event: StreamEvent) => void
  finishMessage: () => void
  setStatus: (s: ProcessingStatus) => void

  // Files
  pendingFiles: File[]
  outputFiles: OutputFile[]
  setPendingFiles: (f: File[]) => void
  removePendingFile: (idx: number) => void
  setOutputFiles: (f: OutputFile[]) => void

  // Example query
  exampleQuery: string | null
  setExampleQuery: (q: string | null) => void
}

export const useAppStore = create<AppStore>()(devtools((set) => ({
  // ── Auth ──
  token: getSavedToken(),
  username: getSavedUsername(),
  role: parseRole(getSavedToken()),
  login: (token, username) => {
    setAuthTokens(token, username)
    set({ token, username, role: parseRole(token), showLoginModal: false })
  },
  logout: () => {
    clearAuthTokens()
    set({
      token: null, username: null, role: null,
      sessionId: null, sessions: [], messages: [], currentMessage: null,
      outputFiles: [],
    })
  },

  // ── UI ──
  sidebarOpen: true,
  panelOpen: false,
  sidebarWidth: 280,
  panelWidth: 380,
  darkMode: (() => {
    if (typeof window === 'undefined') return false
    const saved = localStorage.getItem(DARK_KEY)
    if (saved !== null) return saved === 'true'
    return window.matchMedia('(prefers-color-scheme: dark)').matches
  })(),
  isMobile: typeof window !== 'undefined' && window.innerWidth < 768,
  showLoginModal: false,
  toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),
  setSidebarOpen: (open) => set({ sidebarOpen: open }),
  togglePanel: () => set((s) => ({ panelOpen: !s.panelOpen })),
  setPanelOpen: (open) => set({ panelOpen: open }),
  resizeSidebar: (delta) => set((s) => ({ sidebarWidth: Math.max(200, Math.min(480, s.sidebarWidth + delta)) })),
  resizePanel: (delta) => set((s) => ({ panelWidth: Math.max(260, s.panelWidth + delta) })),
  toggleDarkMode: () => {
    set((s) => {
      const next = !s.darkMode
      document.documentElement.classList.add('disable-transitions')
      document.documentElement.classList.toggle('dark', next)
      document.documentElement.style.colorScheme = next ? 'dark' : 'light'
      const meta = document.querySelector('meta[name="theme-color"]')
      if (meta) meta.setAttribute('content', next ? '#0c1018' : '#fafbfc')
      localStorage.setItem(DARK_KEY, String(next))
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          document.documentElement.classList.remove('disable-transitions')
        })
      })
      return { darkMode: next }
    })
  },
  setIsMobile: (v) => set({ isMobile: v }),
  setShowLoginModal: (v) => set({ showLoginModal: v }),

  // ── Session ──
  sessionId: null,
  sessions: [],
  setSessionId: (id) => set({ sessionId: id }),
  setSessions: (sessions) => set({ sessions }),

  // ── Messages ──
  messages: [],
  currentMessage: null,
  status: 'ready',
  setMessages: (messages) => set({ messages }),
  clearMessages: () => set({ messages: [], currentMessage: null, outputFiles: [], pendingFiles: [], status: 'ready' }),
  addUserMessage: (content, attachments) => {
    const msg: Message = {
      id: genId(), role: 'user', content,
      segments: [{ type: 'text', content }],
      events: [], codeBlocks: [], execLog: [], outputFiles: [],
      isExecuting: false, executingLanguage: null, timestamp: Date.now(),
      attachments,
    }
    set((s) => ({ messages: [...s.messages, msg] }))
  },
  startAssistantMessage: () => {
    const msg: Message = {
      id: genId(), role: 'assistant', content: '',
      segments: [], events: [], codeBlocks: [], execLog: [], outputFiles: [],
      isExecuting: false, executingLanguage: null, timestamp: Date.now(),
    }
    set({ currentMessage: msg, status: 'processing' })
  },
  appendEvent: (event) => {
    if (event.type === 'exec_output') {
      scheduleExecFlush(event.line, set as (fn: (s: any) => any) => void)
      return
    }

    set((s) => {
      if (!s.currentMessage) return s
      const m = { ...s.currentMessage, events: [...s.currentMessage.events, event] }

      switch (event.type) {
        case 'content_delta':
          return handleContentDelta(m, event.content)
        case 'tool_start':
          return handleToolStart(m, event.language)
        case 'code_delta':
          return handleCodeDelta(m, event.content)
        case 'code_block':
          return handleCodeBlock(m, event.code, event.language)
        case 'tool_end':
          return handleToolEnd(m, event.success)
        case 'file_ready':
          return handleFileReady(m, event.name)
        case 'user_choice':
          return handleUserChoice(m, event.question, event.options, event.allow_multiple ?? true)
        case 'search_result':
          return handleSearchResult(m, event.datasets, event.total_count, event.query)
        case 'error':
          return handleError(m, event.message)
        default: {
          return { currentMessage: m }
        }
      }
    })
  },
  finishMessage: () => {
    if (execFlushTimer) { clearTimeout(execFlushTimer); execFlushTimer = null }
    flushExecBuffer(set as any)
    set((s) => {
      if (!s.currentMessage) return { status: 'ready' }
      return { messages: [...s.messages, s.currentMessage], currentMessage: null, status: 'ready' }
    })
  },
  setStatus: (status) => set({ status }),

  // ── Files ──
  pendingFiles: [],
  outputFiles: [],
  setPendingFiles: (f) => set({ pendingFiles: f }),
  removePendingFile: (idx) => set((s) => ({ pendingFiles: s.pendingFiles.filter((_, i) => i !== idx) })),
  setOutputFiles: (f) => set({ outputFiles: f }),

  exampleQuery: null,
  setExampleQuery: (q) => set({ exampleQuery: q }),
}), { name: 'DataMiner', enabled: import.meta.env.DEV }))
