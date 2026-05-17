import { useState, useEffect, useRef, memo } from 'react'
import { useTranslation } from 'react-i18next'
import { cva } from 'class-variance-authority'
import { ChevronDown, ChevronRight, Copy, Check, Terminal, CircleCheck, CircleX, Loader2, Code2 } from 'lucide-react'
import CodeBlock from './CodeBlock'

const cardVariants = cva('my-2.5 rounded-xl border overflow-hidden transition-colors', {
  variants: {
    status: {
      writing: 'border-brand-300/50 dark:border-brand-700/40 bg-brand-50/20 dark:bg-brand-950/10',
      running: 'border-amber-300/50 dark:border-amber-700/40 bg-amber-50/20 dark:bg-amber-950/10',
      done: 'border-surface-200/80 dark:border-surface-700/60 bg-white dark:bg-surface-900/30',
      error: 'border-red-300/50 dark:border-red-700/40 bg-red-50/20 dark:bg-red-950/10',
    },
  },
  defaultVariants: { status: 'done' },
})

const _ERROR_PATTERNS = /\bError\b|Traceback|Exception|FATAL|Errno|ModuleNotFound|NameError|TypeError|ValueError|KeyError|IndexError|SyntaxError|ImportError|FileNotFound|PermissionError|timed out|cannot open|could not find|no package|Execution halted/i

function isRealError(line: string): boolean {
  const raw = line.startsWith('[err] ') ? line.slice(6) : line
  return _ERROR_PATTERNS.test(raw)
}

function stripPrefix(line: string, exitCodeLabel?: string): string {
  if (line.startsWith('[out] ')) return line.slice(6)
  if (line.startsWith('[err] ')) return line.slice(6)
  if (line.startsWith('[exit] ')) {
    const code = line.slice(7).trim()
    return code === '0' ? '' : (exitCodeLabel ?? `Exit code: ${code}`)
  }
  return line
}

interface ActionCardProps {
  code: string
  language: string
  execLog: string[]
  success?: boolean
  isLive?: boolean
}

function ActionCard({ code, language, execLog, success, isLive }: ActionCardProps) {
  const { t } = useTranslation()
  const [userCodeCollapsed, setUserCodeCollapsed] = useState<boolean | null>(null)
  const [userLogCollapsed, setUserLogCollapsed] = useState<boolean | null>(null)
  const [logCopied, setLogCopied] = useState(false)
  const logEndRef = useRef<HTMLDivElement>(null)

  const codeLines = code ? code.trimEnd().split('\n').length : 0
  const isDone = success !== undefined
  const isExecuting = isLive && execLog.length > 0
  const isWritingCode = isLive && !isDone && execLog.length === 0 && code.length > 0

  // User-controlled collapse state takes priority over auto-expand
  const showCode = userCodeCollapsed === null ? (isLive || false) : !userCodeCollapsed
  const showLog = userLogCollapsed === null ? (isLive || false) : !userLogCollapsed

  useEffect(() => {
    if (isLive && showLog && logEndRef.current) {
      logEndRef.current.scrollIntoView({ block: 'nearest' })
    }
  }, [execLog.length, isLive, showLog])

  const handleCopyLog = async (e: React.MouseEvent) => {
    e.stopPropagation()
    const text = execLog.map(l => stripPrefix(l)).join('\n')
    await navigator.clipboard.writeText(text)
    setLogCopied(true)
    setTimeout(() => setLogCopied(false), 2000)
  }

  const toggleCode = (e: React.MouseEvent) => {
    e.stopPropagation()
    setUserCodeCollapsed(showCode ? true : false)
  }

  const toggleLog = (e: React.MouseEvent) => {
    e.stopPropagation()
    setUserLogCollapsed(showLog ? true : false)
  }

  // Unified spinning loader for all active states (executing included)
  const statusIcon = isDone
    ? (success ? <CircleCheck size={13} className="text-emerald-500" /> : <CircleX size={13} className="text-red-400" />)
    : isExecuting
      ? <Loader2 size={13} className="animate-spin text-amber-500" />
      : isWritingCode
        ? <Loader2 size={13} className="animate-spin text-brand-500" />
        : <Loader2 size={13} className="animate-spin text-surface-400" />

  const statusText = isDone
    ? null
    : isExecuting
      ? <span className="text-amber-600 dark:text-amber-400 text-[10px] font-medium ml-auto">{t('actionCard.running')}</span>
      : isWritingCode
        ? <span className="text-brand-500 text-[10px] font-medium ml-auto animate-pulse">{t('actionCard.writing')}</span>
        : null

  const cardStatus = isDone
    ? (success ? 'done' : 'error')
    : isExecuting ? 'running'
    : isWritingCode ? 'writing'
    : 'done'

  return (
    <div className={cardVariants({ status: cardStatus })}>
      {/* Code section header — always clickable */}
      {(code || isLive) && (
        <>
          <button
            onClick={toggleCode}
            className="w-full flex items-center gap-2 px-3 py-2 text-xs transition-colors hover:bg-surface-50/80 dark:hover:bg-surface-800/30 cursor-pointer"
          >
            {showCode ? <ChevronDown size={12} className="text-surface-400" /> : <ChevronRight size={12} className="text-surface-400" />}
            <Code2 size={12} className="text-brand-500/70" />
            <span className="font-medium text-surface-600 dark:text-surface-400 capitalize">{language}</span>
            {codeLines > 0 && <span className="text-surface-400/60">{t('actionCard.lines', { count: codeLines })}</span>}
            <div className="ml-auto flex items-center gap-1.5">
              {statusText}
              {statusIcon}
            </div>
          </button>
          {showCode && code && <CodeBlock code={code.trimEnd()} language={language} />}
        </>
      )}

      {/* Exec log section — always clickable */}
      {execLog.length > 0 && (
        <>
          <div className="border-t border-surface-150/60 dark:border-surface-800/40" />
          <button
            onClick={toggleLog}
            className="w-full flex items-center gap-2 px-3 py-1.5 text-[11px] transition-colors hover:bg-surface-50/80 dark:hover:bg-surface-800/30 cursor-pointer"
          >
            {showLog ? <ChevronDown size={11} className="text-surface-400" /> : <ChevronRight size={11} className="text-surface-400" />}
            <Terminal size={11} className="text-surface-400" />
            <span className="font-medium text-surface-500 dark:text-surface-400">{t('actionCard.output')}</span>
            <span className="text-surface-400/60">{t('actionCard.lines', { count: execLog.length })}</span>
            {isLive && !showLog && (
              <span className="text-amber-500 text-[10px] animate-pulse ml-1">{t('actionCard.streaming')}</span>
            )}
            <div className="ml-auto flex items-center gap-1.5">
              <button
                type="button"
                onClick={handleCopyLog}
                className="p-0.5 rounded hover:text-surface-600 dark:hover:text-surface-300 transition-colors"
                aria-label="Copy log"
              >
                {logCopied ? <Check size={10} className="text-brand-500" /> : <Copy size={10} className="text-surface-400" />}
              </button>
            </div>
          </button>
          {showLog && (
            <pre className="px-3 py-2 text-[11px] leading-relaxed font-mono bg-surface-50/50 dark:bg-surface-900/40 overflow-x-auto max-h-48 overflow-y-auto border-t border-surface-100/60 dark:border-surface-800/30">
              {execLog.map((line, i) => {
                const exitLabel = line.startsWith('[exit] ') ? t('actionCard.exitCode', { code: line.slice(7).trim() }) : undefined
                const raw = stripPrefix(line, exitLabel)
                if (!raw) return null
                const isErr = line.startsWith('[err]')
                const isExit = line.startsWith('[exit]')
                const isError = isErr && isRealError(line)

                return (
                  <div
                    key={`log-${i}`}
                    className={
                      isError ? 'text-red-500/80'
                        : isExit ? 'text-surface-400/60'
                        : isErr ? 'text-surface-400/70'
                        : 'text-surface-600 dark:text-surface-400'
                    }
                  >{raw}</div>
                )
              })}
              <div ref={logEndRef} />
            </pre>
          )}
        </>
      )}

      {/* Waiting state */}
      {isLive && !code && execLog.length === 0 && (
        <div className="px-3 py-2 flex items-center gap-2 text-xs text-surface-400">
          <Loader2 size={12} className="animate-spin text-brand-500" />
          <span>{t('actionCard.preparing')}</span>
        </div>
      )}
    </div>
  )
}

export default memo(ActionCard)
