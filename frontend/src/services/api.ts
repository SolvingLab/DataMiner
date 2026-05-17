import type {
  StreamEvent, SessionInfo, OutputFile, DataPreview,
  SessionMessage, AuthResponse, UsageInfo,
  AdminUser, AdminSession, AuditLog,
} from '@/types'

const API_BASE = import.meta.env.VITE_API_URL || ''
const TOKEN_KEY = 'dataminer-token'
const USERNAME_KEY = 'dataminer-username'

function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setAuthTokens(token: string, username: string) {
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(USERNAME_KEY, username)
}

export function clearAuthTokens() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USERNAME_KEY)
}

export function getSavedToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function getSavedUsername(): string | null {
  return localStorage.getItem(USERNAME_KEY)
}

function authHeaders(): Record<string, string> {
  const h: Record<string, string> = { 'Content-Type': 'application/json' }
  const t = getToken()
  if (t) h['Authorization'] = `Bearer ${t}`
  return h
}

function handle401() {
  clearAuthTokens()
  import('@/store').then(({ useAppStore }) => {
    useAppStore.getState().setShowLoginModal(true)
  }).catch(() => {
    window.location.reload()
  })
}

function isAuthError(status: number): boolean {
  return status === 401 || status === 403
}

async function fetchJSON<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${url}`, { ...init, headers: { ...authHeaders(), ...init?.headers } })
  if (isAuthError(res.status) && !url.startsWith('/api/auth/')) {
    handle401()
    throw new Error('Unauthorized')
  }
  if (!res.ok) {
    const text = await res.text()
    throw new Error(text || `API error ${res.status}`)
  }
  return res.json()
}

// ── Auth ──

export async function authLogin(username: string, password: string): Promise<AuthResponse> {
  return fetchJSON('/api/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) })
}

export async function authRegister(username: string, password: string): Promise<AuthResponse> {
  return fetchJSON('/api/auth/register', { method: 'POST', body: JSON.stringify({ username, password }) })
}

// ── Sessions ──

export async function createSession(title = 'New Chat'): Promise<SessionInfo> {
  return fetchJSON('/api/sessions', { method: 'POST', body: JSON.stringify({ title }) })
}

export async function listSessions(): Promise<{ sessions: SessionInfo[] }> {
  return fetchJSON('/api/sessions')
}

export async function deleteSession(id: string): Promise<void> {
  await fetchJSON(`/api/sessions/${id}`, { method: 'DELETE' })
}

export async function getMessages(sessionId: string, signal?: AbortSignal): Promise<{ messages: SessionMessage[] }> {
  return fetchJSON(`/api/sessions/${sessionId}/messages`, { signal })
}

// ── Files ──

export async function listOutputFiles(sessionId: string): Promise<{ files: OutputFile[] }> {
  return fetchJSON(`/api/sessions/${sessionId}/files`)
}

export async function getFilePreview(sessionId: string, filename: string): Promise<DataPreview> {
  return fetchJSON(`/api/sessions/${sessionId}/files/${encodeURIComponent(filename)}/preview`)
}

export async function downloadFile(sessionId: string, filename: string): Promise<void> {
  const headers: Record<string, string> = {}
  const t = getToken()
  if (t) headers['Authorization'] = `Bearer ${t}`
  const res = await fetch(`${API_BASE}/api/sessions/${sessionId}/files/${encodeURIComponent(filename)}/download`, { headers })
  if (isAuthError(res.status)) { handle401(); throw new Error('Unauthorized') }
  if (!res.ok) throw new Error(`Download failed: ${res.status}`)
  const blob = await res.blob()
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(a.href)
}

// ── Usage ──

export async function getUsage(): Promise<UsageInfo> {
  return fetchJSON('/api/usage')
}

// ── Upload ──

const UPLOAD_TIMEOUT_MS = 300_000

export async function uploadFile(
  sessionId: string,
  file: File,
  onProgress?: (pct: number) => void,
): Promise<Record<string, unknown>> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${API_BASE}/api/sessions/${sessionId}/upload`)
    const t = getToken()
    if (t) xhr.setRequestHeader('Authorization', `Bearer ${t}`)
    xhr.timeout = UPLOAD_TIMEOUT_MS
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100))
    }
    xhr.onload = () => {
      if (isAuthError(xhr.status)) { handle401(); reject(new Error('Unauthorized')); return }
      if (xhr.status >= 200 && xhr.status < 300) {
        try { resolve(JSON.parse(xhr.responseText)) }
        catch { reject(new Error('Invalid server response')) }
      } else {
        reject(new Error(`Upload failed: ${xhr.status}`))
      }
    }
    xhr.onerror = () => reject(new Error('Upload failed'))
    xhr.ontimeout = () => reject(new Error('Upload timed out'))
    xhr.onabort = () => reject(new Error('Upload aborted'))
    const fd = new FormData()
    fd.append('file', file)
    xhr.send(fd)
  })
}

// ── Admin ──

export async function adminListUsers(): Promise<{ users: AdminUser[] }> { return fetchJSON('/api/admin/users') }
export async function adminDeleteUser(userId: string): Promise<void> { await fetchJSON(`/api/admin/users/${userId}`, { method: 'DELETE' }) }
export async function adminListSessions(): Promise<{ sessions: AdminSession[] }> { return fetchJSON('/api/admin/sessions') }
export async function adminDeleteSession(sessionId: string): Promise<void> { await fetchJSON(`/api/admin/sessions/${sessionId}`, { method: 'DELETE' }) }
export async function adminUpdateRole(userId: string, role: string): Promise<void> { await fetchJSON(`/api/admin/users/${userId}/role`, { method: 'PUT', body: JSON.stringify({ role }) }) }
export async function adminResetPassword(userId: string, password: string): Promise<void> { await fetchJSON(`/api/admin/users/${userId}/password`, { method: 'PUT', body: JSON.stringify({ password }) }) }
export async function adminGetStats(): Promise<{ users: number; sessions: number; messages: number; disk_bytes: number }> { return fetchJSON('/api/admin/stats') }
export async function adminUpdateStatus(userId: string, status: string): Promise<void> { await fetchJSON(`/api/admin/users/${userId}/status`, { method: 'PUT', body: JSON.stringify({ status }) }) }
export async function adminGetLogs(limit = 100, offset = 0): Promise<{ logs: AuditLog[] }> { return fetchJSON(`/api/admin/logs?limit=${limit}&offset=${offset}`) }

// ── SSE Streaming ──

const STREAM_TIMEOUT_MS = 1_800_000
const STALL_TIMEOUT_MS = 1_800_000

export async function* streamQuery(
  query: string,
  sessionId: string,
  signal?: AbortSignal,
): AsyncGenerator<StreamEvent, void, unknown> {
  const res = await fetch(`${API_BASE}/api/sessions/${sessionId}/query/stream`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({ query }),
    signal,
  })
  if (isAuthError(res.status)) { handle401(); throw new Error('Unauthorized') }
  if (!res.ok) throw new Error(`Stream error ${res.status}`)

  if (!res.body) throw new Error('Response body is null')
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  const startTime = Date.now()

  try {
    while (true) {
      if (Date.now() - startTime > STREAM_TIMEOUT_MS) {
        yield { type: 'error', message: 'Stream timed out' }
        return
      }

      let result: ReadableStreamReadResult<Uint8Array>
      try {
        let stallTimer: ReturnType<typeof setTimeout> | undefined
        result = await Promise.race([
          reader.read(),
          new Promise<never>((_, reject) => {
            stallTimer = setTimeout(() => reject(new Error('No response for 30 minutes')), STALL_TIMEOUT_MS)
          }),
        ]).finally(() => { if (stallTimer) clearTimeout(stallTimer) })
      } catch (stallErr) {
        yield { type: 'error', message: (stallErr as Error).message }
        return
      }

      const { done, value } = result
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        const trimmed = line.trim()
        if (trimmed.startsWith('data: ')) {
          try { yield JSON.parse(trimmed.slice(6)) as StreamEvent } catch { /* skip malformed */ }
        }
      }
    }

    if (buffer.trim().startsWith('data: ')) {
      try { yield JSON.parse(buffer.trim().slice(6)) as StreamEvent } catch { /* skip */ }
    }
  } finally {
    reader.cancel().catch(() => {})
  }
}
