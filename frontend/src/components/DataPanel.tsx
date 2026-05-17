import { useState, useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { useAppStore } from '@/store'
import { listOutputFiles, getFilePreview, downloadFile } from '@/services/api'
import type { OutputFile, DataPreview } from '@/types'
import { Download, Eye, EyeOff, FolderOpen, RefreshCw, X, Sparkles, ChevronDown, ChevronRight } from 'lucide-react'
import ScrollArea from './ScrollArea'
import { Skeleton } from './ui/skeleton'

const CLEANED_PATTERNS = /standardized|cleaned|clean_clinical|data_dictionary|prognosis|final/i

export default function DataPanel() {
  const { t } = useTranslation()
  const sessionId = useAppStore((s) => s.sessionId)
  const setPanelOpen = useAppStore((s) => s.setPanelOpen)
  const currentOutputFiles = useAppStore((s) => s.currentMessage?.outputFiles.length ?? 0)
  const finishedMessages = useAppStore((s) => s.messages.length)
  const [files, setFiles] = useState<OutputFile[]>([])
  const [preview, setPreview] = useState<DataPreview | null>(null)
  const [previewFile, setPreviewFile] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [cleanedOpen, setCleanedOpen] = useState(true)
  const [allFilesOpen, setAllFilesOpen] = useState(true)

  const refresh = async (sid: string) => {
    setLoading(true)
    try {
      const data = await listOutputFiles(sid)
      if (useAppStore.getState().sessionId === sid) {
        setFiles(data.files)
      }
    } catch { /* ignore */ }
    setLoading(false)
  }

  useEffect(() => {
    if (sessionId) refresh(sessionId)
    else setFiles([])
  }, [sessionId, currentOutputFiles, finishedMessages])

  const closePreview = () => {
    setPreview(null)
    setPreviewFile(null)
  }

  const togglePreview = async (name: string) => {
    if (previewFile === name) {
      closePreview()
      return
    }
    if (!sessionId) return
    setPreviewFile(name)
    setPreview(null)
    try {
      const data = await getFilePreview(sessionId, name)
      setPreview(data)
    } catch {
      setPreview({ type: 'error', message: t('dataPanel.previewFailed') })
    }
  }

  const handleDownload = async (name: string) => {
    if (!sessionId) return
    try { await downloadFile(sessionId, name) } catch { /* ignore */ }
  }

  const formatSize = (bytes: number) => {
    if (bytes < 1024) return `${bytes} B`
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  }

  const renderFileRow = (f: OutputFile) => {
    const isPreviewing = previewFile === f.name

    return (
      <div key={f.name}>
        {/* File info row */}
        <div className="px-4 py-3 hover:bg-surface-50 dark:hover:bg-surface-900 transition-colors">
          <div className="flex items-center gap-2">
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-surface-800 dark:text-surface-200 truncate">{f.name}</p>
              <p className="text-xs text-surface-400 mt-0.5">{formatSize(f.size_bytes)}</p>
            </div>
            <div className="flex items-center gap-0.5 shrink-0">
              <button
                onClick={() => togglePreview(f.name)}
                className={`p-1.5 rounded-lg transition-colors ${
                  isPreviewing
                    ? 'text-brand-500 bg-brand-50 dark:bg-brand-950/40'
                    : 'text-surface-400 hover:text-brand-500 hover:bg-surface-100 dark:hover:bg-surface-800'
                }`}
                aria-label={isPreviewing ? 'Close preview' : 'Preview'}
                title={isPreviewing ? 'Close preview' : 'Preview'}
              >
                {isPreviewing ? <EyeOff size={14} /> : <Eye size={14} />}
              </button>
              <button
                onClick={() => handleDownload(f.name)}
                className="p-1.5 rounded-lg text-surface-400 hover:text-brand-500 hover:bg-surface-100 dark:hover:bg-surface-800 transition-colors"
                aria-label="Download"
                title="Download"
              >
                <Download size={14} />
              </button>
            </div>
          </div>
        </div>

        {/* Preview section — always visible when active, no container query */}
        {isPreviewing && (
          <div className="border-t border-surface-200/60 dark:border-surface-800/40 bg-surface-50/50 dark:bg-surface-900/30">
            <div className="px-4 py-2 flex items-center gap-2">
              <span className="text-xs font-medium text-surface-600 dark:text-surface-400 min-w-0 truncate flex-1">
                {previewFile}
                {preview?.shape && ` (${preview.shape[0]} × ${preview.shape[1]})`}
              </span>
              <button
                onClick={closePreview}
                className="shrink-0 p-1 rounded-md text-surface-400 hover:text-surface-600 hover:bg-surface-100 dark:hover:bg-surface-800 transition-colors"
                aria-label="Close preview"
              >
                <X size={12} />
              </button>
            </div>

            {!preview && (
              <div className="px-4 py-3 space-y-1.5">
                <Skeleton className="h-3 w-full" />
                <Skeleton className="h-3 w-3/4" />
                <Skeleton className="h-3 w-1/2" />
              </div>
            )}

            {preview?.type === 'table' && preview.rows && (
              <div className="overflow-auto max-h-80">
                <table className="text-xs w-full">
                  <thead>
                    <tr className="bg-surface-100 dark:bg-surface-800">
                      {preview.columns?.map((col) => (
                        <th key={col} className="px-2 py-1.5 text-left font-medium text-surface-600 dark:text-surface-400 whitespace-nowrap">
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((row, ri) => (
                      <tr key={`row-${ri}`} className="border-t border-surface-100 dark:border-surface-800">
                        {preview.columns?.map((col) => (
                          <td key={col} className="px-2 py-1 text-surface-700 dark:text-surface-300 whitespace-nowrap max-w-[200px] truncate">
                            {String(row[col] ?? '')}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {preview?.type === 'text' && preview.content && (
              <pre className="px-4 py-3 text-xs leading-relaxed font-mono text-surface-700 dark:text-surface-300 whitespace-pre-wrap overflow-auto max-h-80">
                {preview.content}
              </pre>
            )}

            {preview?.type === 'error' && (
              <p className="px-4 py-2 text-xs text-red-500">{preview.message}</p>
            )}
          </div>
        )}
      </div>
    )
  }

  const cleanedFiles = files.filter(f => CLEANED_PATTERNS.test(f.name))
  const otherFiles = files.filter(f => !CLEANED_PATTERNS.test(f.name))

  return (
    <div className="h-full flex flex-col bg-white dark:bg-surface-950 border-l border-surface-200 dark:border-surface-800">
      {/* Panel Header */}
      <div data-slot="panel-header" className="flex items-center justify-between px-4 py-3 border-b border-surface-200 dark:border-surface-800">
        <div className="flex items-center gap-2">
          <FolderOpen size={16} className="text-brand-500" />
          <span className="text-sm font-semibold text-surface-800 dark:text-surface-200">
            {t('dataPanel.title')}
          </span>
          <span className="text-xs text-surface-400">({files.length})</span>
        </div>
        <div className="flex items-center gap-1">
          <button
            onClick={() => sessionId && refresh(sessionId)}
            className="p-1.5 rounded-lg text-surface-400 hover:text-surface-600 hover:bg-surface-100 dark:hover:bg-surface-800 transition-colors"
            aria-label="Refresh files"
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
          </button>
          <button
            onClick={() => setPanelOpen(false)}
            className="p-1.5 rounded-lg text-surface-400 hover:text-surface-600 hover:bg-surface-100 dark:hover:bg-surface-800 transition-colors"
            aria-label="Close panel"
          >
            <X size={14} />
          </button>
        </div>
      </div>

      <ScrollArea className="flex-1">
        {loading && files.length === 0 ? (
          <div className="p-4 space-y-3">
            {Array.from({ length: 3 }).map((_, i) => (
              <div key={i} className="space-y-1.5">
                <Skeleton className="h-4 w-3/4" />
                <Skeleton className="h-3 w-1/3" />
              </div>
            ))}
          </div>
        ) : files.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-surface-400 py-16">
            <FolderOpen size={32} className="mb-2 opacity-30" />
            <p className="text-sm">{t('dataPanel.empty')}</p>
          </div>
        ) : (
          <div>
            {cleanedFiles.length > 0 && (
              <div>
                <button
                  onClick={() => setCleanedOpen(!cleanedOpen)}
                  className="w-full flex items-center gap-2 px-4 py-2.5 text-xs font-semibold text-brand-600 dark:text-brand-400 bg-brand-50/50 dark:bg-brand-950/20 border-b border-surface-200 dark:border-surface-800 hover:bg-brand-50 dark:hover:bg-brand-950/30 transition-colors"
                >
                  {cleanedOpen ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                  <Sparkles size={12} />
                  <span>{t('dataPanel.cleanedFiles')}</span>
                  <span className="text-brand-400/60">({cleanedFiles.length})</span>
                </button>
                {cleanedOpen && (
                  <div className="divide-y divide-surface-100 dark:divide-surface-800">
                    {cleanedFiles.map((f) => renderFileRow(f))}
                  </div>
                )}
              </div>
            )}

            {otherFiles.length > 0 && (
              <div>
                {cleanedFiles.length > 0 && (
                  <button
                    onClick={() => setAllFilesOpen(!allFilesOpen)}
                    className="w-full flex items-center gap-2 px-4 py-2.5 text-xs font-semibold text-surface-600 dark:text-surface-400 bg-surface-50/50 dark:bg-surface-900/20 border-b border-surface-200 dark:border-surface-800 hover:bg-surface-100 dark:hover:bg-surface-800/30 transition-colors"
                  >
                    {allFilesOpen ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                    <FolderOpen size={12} />
                    <span>{t('dataPanel.allFiles')}</span>
                    <span className="text-surface-400/60">({otherFiles.length})</span>
                  </button>
                )}
                {(allFilesOpen || cleanedFiles.length === 0) && (
                  <div className="divide-y divide-surface-100 dark:divide-surface-800">
                    {otherFiles.map((f) => renderFileRow(f))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </ScrollArea>
    </div>
  )
}
