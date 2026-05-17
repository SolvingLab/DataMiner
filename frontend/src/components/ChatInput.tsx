import { useState, useRef, useCallback, useEffect } from 'react'
import { useAppStore } from '@/store'
import { Paperclip, X, FileSpreadsheet, Square, ArrowUp } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useStreamChat } from '@/hooks/useStreamChat'
import { Button } from './ui/button'
import { Badge } from './ui/badge'

const ALLOWED_EXT = new Set([
  '.csv', '.tsv', '.txt', '.xlsx', '.xls', '.json', '.gz', '.zip',
  '.rds', '.h5', '.h5ad', '.h5seurat', '.loom', '.mtx',
  '.bam', '.bed', '.vcf', '.parquet', '.feather', '.arrow',
])

export default function ChatInput() {
  const { t } = useTranslation()
  const [input, setInput] = useState('')
  const [isUploading, setIsUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(0)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const status = useAppStore((s) => s.status)
  const pendingFiles = useAppStore((s) => s.pendingFiles)
  const setPendingFiles = useAppStore((s) => s.setPendingFiles)
  const removePendingFile = useAppStore((s) => s.removePendingFile)

  const exampleQuery = useAppStore((s) => s.exampleQuery)
  const setExampleQuery = useAppStore((s) => s.setExampleQuery)
  const isProcessing = status === 'processing' || status === 'connecting'

  const { send, stop } = useStreamChat()

  useEffect(() => {
    if (exampleQuery) {
      setInput(exampleQuery)
      setExampleQuery(null)
      textareaRef.current?.focus()
    }
  }, [exampleQuery, setExampleQuery])

  useEffect(() => {
    const el = textareaRef.current
    if (el) { el.style.height = 'auto'; el.style.height = `${Math.min(el.scrollHeight, 200)}px` }
  }, [input])

  const handleSubmit = useCallback(async () => {
    const query = input.trim()
    if (!query && pendingFiles.length === 0) return
    if (isProcessing) return

    const filesToSend = [...pendingFiles]
    setInput('')
    setPendingFiles([])

    if (filesToSend.length > 0) {
      setIsUploading(true)
      await send(query, {
        files: filesToSend,
        onUploadProgress: setUploadProgress,
      })
      setIsUploading(false)
      setUploadProgress(0)
    } else {
      await send(query)
    }
  }, [input, pendingFiles, isProcessing, setPendingFiles, send])

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSubmit() }
  }

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!useAppStore.getState().token) { useAppStore.getState().setShowLoginModal(true); e.target.value = ''; return }
    const allFiles = Array.from(e.target.files || [])
    const valid = allFiles.filter(f => ALLOWED_EXT.has(('.' + (f.name.split('.').pop() || '')).toLowerCase()))
    if (valid.length > 0) setPendingFiles([...pendingFiles, ...valid])
    e.target.value = ''
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    if (!useAppStore.getState().token) { useAppStore.getState().setShowLoginModal(true); return }
    const allFiles = Array.from(e.dataTransfer.files)
    const valid = allFiles.filter(f => ALLOWED_EXT.has(('.' + (f.name.split('.').pop() || '')).toLowerCase()))
    if (valid.length > 0) setPendingFiles([...pendingFiles, ...valid])
  }

  const canSubmit = input.trim() || pendingFiles.length > 0

  return (
    <div className="px-4 py-3 max-w-3xl mx-auto w-full" onDragOver={(e) => e.preventDefault()} onDrop={handleDrop}>
      {pendingFiles.length > 0 && (
        <div className="flex flex-wrap gap-2 mb-2.5">
          {pendingFiles.map((file, i) => (
            <Badge key={i} variant="default" className="gap-1.5 py-1.5 px-3">
              <FileSpreadsheet size={13} />
              <span className="max-w-[120px] truncate">{file.name}</span>
              <button onClick={() => removePendingFile(i)} className="ml-0.5 hover:text-red-500 transition-colors" aria-label="Remove file"><X size={12} /></button>
            </Badge>
          ))}
        </div>
      )}

      {isUploading && (
        <div className="mb-2.5">
          <div className="h-1 rounded-full bg-surface-200 dark:bg-surface-700 overflow-hidden">
            <div className="h-full bg-gradient-to-r from-brand-400 to-brand-600 transition-all duration-300 rounded-full" style={{ width: `${uploadProgress}%` }} />
          </div>
          <p className="text-xs text-surface-400 mt-1">{t('chatInput.uploading', { progress: uploadProgress })}</p>
        </div>
      )}

      <div className="relative flex items-end gap-2 p-2.5 rounded-2xl border border-surface-200 dark:border-surface-700 bg-surface-50 dark:bg-surface-900 shadow-sm focus-within:border-brand-400 dark:focus-within:border-brand-600 focus-within:shadow-md transition-[border-color,box-shadow] duration-200">
        <input ref={fileInputRef} type="file" multiple accept=".csv,.tsv,.txt,.xlsx,.xls,.json,.gz,.zip,.rds,.h5,.h5ad,.h5seurat,.loom,.mtx,.bam,.bed,.vcf,.parquet,.feather,.arrow" className="hidden" onChange={handleFileSelect} />
        <button
          onClick={() => fileInputRef.current?.click()}
          className="p-2 rounded-xl text-surface-400 hover:text-brand-600 hover:bg-brand-50/80 dark:hover:bg-brand-950/40 transition-all shrink-0"
          aria-label="Attach file"
        >
          <Paperclip size={18} />
        </button>
        <textarea
          ref={textareaRef} value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={t('chatInput.placeholder')}
          rows={1}
          className="flex-1 resize-none bg-transparent outline-none text-sm text-surface-900 dark:text-surface-100 placeholder:text-surface-400 leading-relaxed py-1.5 max-h-[200px]"
        />
        {isProcessing ? (
          <button
            onClick={stop}
            className="p-2.5 rounded-xl bg-red-500/10 text-red-600 hover:bg-red-500/20 transition-all shrink-0"
            aria-label="Stop"
          >
            <Square size={14} fill="currentColor" />
          </button>
        ) : (
          <button
            onClick={handleSubmit}
            disabled={!canSubmit}
            className={`p-2.5 rounded-xl transition-all shrink-0 ${canSubmit ? 'bg-brand-600 text-white hover:bg-brand-700' : 'bg-surface-200/80 dark:bg-surface-800/60 text-surface-400 cursor-default'}`}
            aria-label="Send"
          >
            <ArrowUp size={16} strokeWidth={2.5} />
          </button>
        )}
      </div>
      <p className="text-center text-[11px] text-surface-400 mt-2">{t('chatInput.hint')}</p>
    </div>
  )
}
