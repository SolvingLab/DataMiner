import { useRef, useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { useAppStore } from '@/store'
import { createSession, uploadFile, streamQuery, listSessions } from '@/services/api'
import { showToast } from '@/components/Toast'
import type { FileAttachment } from '@/types'

let _sessionPromise: Promise<string> | null = null

export function useStreamChat() {
  const { t } = useTranslation()
  const abortRef = useRef<AbortController | null>(null)

  const ensureSession = async (): Promise<string> => {
    const store = useAppStore.getState()
    if (store.sessionId) return store.sessionId
    if (_sessionPromise) return _sessionPromise
    _sessionPromise = createSession().then(async (session) => {
      store.setSessionId(session.id)
      const data = await listSessions()
      store.setSessions(data.sessions)
      return session.id
    }).finally(() => { _sessionPromise = null })
    return _sessionPromise
  }

  const send = useCallback(async (
    text: string,
    opts?: {
      files?: File[]
      onUploadProgress?: (pct: number) => void
    },
  ) => {
    const store = useAppStore.getState()
    if (!store.token) { store.setShowLoginModal(true); return }

    const isProcessing = store.status === 'processing' || store.status === 'connecting'
    if (isProcessing) return

    let sid: string
    try {
      sid = await ensureSession()
    } catch {
      showToast(t('chatInput.toastSessionFailed'), 'error')
      return
    }

    const attachments: FileAttachment[] = []
    let lastFilename: string | null = null

    if (opts?.files && opts.files.length > 0) {
      for (const file of opts.files) {
        try {
          const result = await uploadFile(sid, file, opts.onUploadProgress)
          const uploadedName = (result as { filename?: string }).filename ?? file.name
          lastFilename = uploadedName
          attachments.push({ name: uploadedName, size: file.size, type: file.type || guessFileType(uploadedName) })
        } catch {
          showToast(t('chatInput.toastUploadFailed', { name: file.name }), 'error')
        }
      }
    }

    const filePrefix = lastFilename ? t('chatInput.uploadPrefix', { filename: lastFilename }) : ''
    const defaultAction = lastFilename ? t('chatInput.defaultAction', { filename: lastFilename }) : ''
    const fullQuery = filePrefix + (text.trim() || defaultAction)
    if (!fullQuery.trim()) return

    const displayText = text.trim() || (lastFilename ? t('chatInput.defaultAction', { filename: lastFilename }) : '')
    store.addUserMessage(displayText, attachments.length > 0 ? attachments : undefined)
    store.startAssistantMessage()

    const controller = new AbortController()
    abortRef.current = controller

    try {
      for await (const event of streamQuery(fullQuery, sid, controller.signal)) {
        if (controller.signal.aborted) break
        store.appendEvent(event)
      }
    } catch (err: unknown) {
      if (err instanceof Error && err.name !== 'AbortError') {
        const isTimeout = err.message.includes('No response') || err.message.includes('timed out')
        store.appendEvent({
          type: 'error',
          message: isTimeout ? t('chatInput.errorTimeout') : t('chatInput.errorDisconnect'),
        })
        store.setStatus('error')
        showToast(
          isTimeout ? t('chatInput.errorTimeout') : t('chatInput.toastConnectionLost'),
          'error',
        )
      }
    } finally {
      store.finishMessage()
      abortRef.current = null
    }
  }, [t])

  const stop = useCallback(() => {
    abortRef.current?.abort()
  }, [])

  const isActive = useCallback(() => abortRef.current !== null, [])

  return { send, stop, isActive }
}

function guessFileType(name: string): string {
  const ext = name.split('.').pop()?.toLowerCase() ?? ''
  const map: Record<string, string> = {
    csv: 'text/csv', tsv: 'text/tab-separated-values', txt: 'text/plain',
    xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    xls: 'application/vnd.ms-excel', json: 'application/json',
    gz: 'application/gzip', zip: 'application/zip',
    h5: 'application/x-hdf5', h5ad: 'application/x-hdf5',
    parquet: 'application/x-parquet',
  }
  return map[ext] ?? 'application/octet-stream'
}
