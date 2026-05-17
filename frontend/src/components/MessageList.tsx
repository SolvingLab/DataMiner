import { useEffect, useRef, useState, memo } from 'react'
import { useTranslation } from 'react-i18next'
import { useAppStore } from '@/store'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Message, MessageSegment, FileAttachment } from '@/types'
import BrandLogo, { UserAvatar } from '@/components/BrandLogo'
import ActionCard from '@/components/ActionCard'
import DatasetChoice from '@/components/DatasetChoice'
import DatasetList from '@/components/DatasetList'
import { Loader2, Sparkles, Code2, Brain, FileSpreadsheet, FileText, FileArchive, File } from 'lucide-react'

const markdownComponents = {
  code({ className, children, ...props }: any) {
    const match = /language-(\w+)/.exec(className || '')
    const code = String(children).replace(/\n$/, '')
    if (match && code.includes('\n')) {
      return (
        <div className="my-2 rounded-xl border border-surface-200/80 dark:border-surface-700/60 overflow-hidden bg-white dark:bg-surface-900/30">
          <pre className="overflow-x-auto bg-surface-50/80 dark:bg-surface-900/40 text-surface-700 dark:text-surface-300 px-4 py-3 text-[12.5px] leading-[1.7] font-mono m-0">
            <code>{code}</code>
          </pre>
        </div>
      )
    }
    return (
      <code className={`${className || ''} px-1.5 py-0.5 rounded-md bg-surface-100 dark:bg-surface-800 text-brand-600 dark:text-brand-400 text-[0.85em] font-mono`} {...props}>
        {children}
      </code>
    )
  },
}

type AgentPhase = 'thinking' | 'writing' | 'executing' | 'analyzing'

function derivePhase(msg: Message): AgentPhase {
  const lastAction = [...msg.segments].reverse().find(s => s.type === 'action')
  if (!lastAction || lastAction.type !== 'action') return 'thinking'

  const block = lastAction.block
  if (block.success !== undefined) return 'analyzing'
  if (block.execLog.length > 0) return 'executing'
  if (block.code.length > 0) return 'writing'
  return 'thinking'
}

const phaseConfig: Record<AgentPhase, { icon: typeof Loader2; label: string; color: string }> = {
  thinking: { icon: Brain, label: 'Thinking...', color: 'text-brand-500' },
  writing: { icon: Code2, label: 'Writing code...', color: 'text-brand-500' },
  executing: { icon: Loader2, label: 'Running...', color: 'text-amber-500' },
  analyzing: { icon: Sparkles, label: 'Analyzing results...', color: 'text-violet-500' },
}

function AgentActivity({ message }: { message: Message }) {
  const { t } = useTranslation()
  const [seconds, setSeconds] = useState(0)
  const phase = derivePhase(message)
  const config = phaseConfig[phase]
  const Icon = config.icon

  useEffect(() => {
    setSeconds(0)
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(timer)
  }, [phase])

  const actionCount = message.segments.filter(s => s.type === 'action').length
  const completedCount = message.segments.filter(s => s.type === 'action' && s.block.success !== undefined).length

  return (
    <div className="mt-3 space-y-2">
      {/* Progress dots — show completed steps */}
      {actionCount > 0 && (
        <div className="flex items-center gap-1.5">
          {message.segments.filter(s => s.type === 'action').map((seg, i) => (
            <div
              key={`step-${seg.type === 'action' ? seg.block.language : ''}-${i}`}
              className={`h-1 rounded-full transition-all duration-500 ${
                i < completedCount
                  ? 'w-6 bg-brand-400'
                  : i === completedCount
                    ? 'w-8 bg-brand-500 animate-pulse'
                    : 'w-3 bg-surface-300 dark:bg-surface-700'
              }`}
            />
          ))}
        </div>
      )}

      {/* Phase indicator */}
      <div className="flex items-center gap-2">
        <div className="relative">
          <Icon size={13} className={`${config.color} ${
            phase === 'thinking' || phase === 'analyzing' ? 'animate-pulse' : 'animate-spin'
          }`} />
        </div>
        <span className={`text-xs ${config.color}`}>
          {phase === 'executing'
            ? t('messageList.statusExecuting', { lang: message.executingLanguage || 'code' })
            : phase === 'writing'
              ? t('messageList.statusWriting', { lang: message.executingLanguage || 'code' })
              : phase === 'analyzing'
                ? t('messageList.statusAnalyzing')
                : t('messageList.statusThinking')}
        </span>
        <span className="tabular-nums text-[11px] text-surface-400/60">{seconds}s</span>
      </div>
    </div>
  )
}

function TextBlock({ content }: { content: string }) {
  const trimmed = content.trim()
  if (!trimmed) return null
  return (
    <div className="prose prose-sm prose-chat dark:prose-invert max-w-none text-surface-800 dark:text-surface-200">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>{trimmed}</ReactMarkdown>
    </div>
  )
}

function SegmentRenderer({ segments, isStreaming }: { segments: MessageSegment[]; isStreaming: boolean }) {
  return (
    <>
      {segments.map((seg, i) => {
        if (seg.type === 'text') {
          return <TextBlock key={`text-${i}`} content={seg.content} />
        }
        if (seg.type === 'action') {
          if (seg.block.language === 'search' && !seg.block.code && seg.block.success !== undefined) {
            return null
          }
          const isLastAction = !segments.slice(i + 1).some(s => s.type === 'action')
          const isLive = isStreaming && isLastAction && seg.block.success === undefined
          return (
            <ActionCard
              key={`action-${seg.block.language}-${i}`}
              code={seg.block.code}
              language={seg.block.language}
              execLog={seg.block.execLog}
              success={seg.block.success}
              isLive={isLive}
            />
          )
        }
        if (seg.type === 'search') {
          const isRec = seg.data.query.startsWith('recommendations for ')
          return (
            <DatasetList
              key={`search-${seg.data.query}-${i}`}
              data={seg.data}
              isRecommendation={isRec}
            />
          )
        }
        return null
      })}
    </>
  )
}

function parseContentToSegments(content: string): MessageSegment[] {
  const segments: MessageSegment[] = []
  const codeBlockRegex = /```(\w+)\n([\s\S]*?)```/g
  let lastIdx = 0
  let match
  while ((match = codeBlockRegex.exec(content)) !== null) {
    const before = content.slice(lastIdx, match.index)
    if (before.trim()) segments.push({ type: 'text', content: before })
    segments.push({ type: 'action', block: { code: match[2].trim(), language: match[1], execLog: [], success: true } })
    lastIdx = match.index + match[0].length
  }
  const after = content.slice(lastIdx)
  if (after.trim()) segments.push({ type: 'text', content: after })
  return segments
}

function getFileIcon(name: string) {
  const ext = name.split('.').pop()?.toLowerCase() ?? ''
  if (['csv', 'tsv', 'xlsx', 'xls', 'parquet', 'feather', 'arrow'].includes(ext)) return FileSpreadsheet
  if (['gz', 'zip', 'tar'].includes(ext)) return FileArchive
  if (['txt', 'json', 'md'].includes(ext)) return FileText
  return File
}

function getFileIconColor(name: string) {
  const ext = name.split('.').pop()?.toLowerCase() ?? ''
  if (['xlsx', 'xls'].includes(ext)) return 'bg-emerald-500'
  if (['csv', 'tsv'].includes(ext)) return 'bg-brand-500'
  if (['parquet', 'feather', 'arrow'].includes(ext)) return 'bg-blue-500'
  if (['gz', 'zip'].includes(ext)) return 'bg-amber-500'
  if (['json'].includes(ext)) return 'bg-yellow-500'
  return 'bg-surface-400'
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes}B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)}MB`
}

function FileCard({ file }: { file: FileAttachment }) {
  const Icon = getFileIcon(file.name)
  const ext = file.name.split('.').pop()?.toUpperCase() ?? ''
  return (
    <div className="flex items-center gap-3 px-3 py-2.5 rounded-xl bg-white/90 dark:bg-surface-800/80 border border-surface-200/60 dark:border-surface-700/60 max-w-[260px]">
      <div className={`shrink-0 w-9 h-9 rounded-lg ${getFileIconColor(file.name)} flex items-center justify-center`}>
        <Icon size={18} className="text-white" />
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-surface-800 dark:text-surface-200 truncate">{file.name}</p>
        <p className="text-[11px] text-surface-400">{ext} {formatFileSize(file.size)}</p>
      </div>
    </div>
  )
}

const MessageBubble = memo(({ message }: { message: Message }) => {
  const isUser = message.role === 'user'

  const segments = message.segments?.length > 0
    ? message.segments
    : parseContentToSegments(message.content)

  return (
    <div className={`flex gap-3 ${isUser ? 'flex-row-reverse' : ''}`}>
      <div className="shrink-0 mt-1">
        {isUser ? <UserAvatar /> : <BrandLogo size={28} />}
      </div>
      <div className="min-w-0 max-w-[85%]">
        {isUser ? (
          <div className="space-y-2 flex flex-col items-end">
            {message.attachments && message.attachments.length > 0 && (
              <div className="space-y-1.5">
                {message.attachments.map((f) => (
                  <FileCard key={f.name} file={f} />
                ))}
              </div>
            )}
            <div className="inline-block px-4 py-2.5 rounded-2xl rounded-tr-md bg-brand-500 text-white text-sm leading-relaxed text-left prose prose-sm prose-invert max-w-none [&>p]:m-0 [&>ul]:m-0 [&>ol]:m-0 [&>p+p]:mt-1.5">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
            </div>
          </div>
        ) : (
          <div className="space-y-1">
            <SegmentRenderer segments={segments} isStreaming={false} />
            {message.choices && <DatasetChoice choices={message.choices} messageId={message.id} />}
          </div>
        )}
      </div>
    </div>
  )
})

export default function MessageList() {
  const messages = useAppStore((s) => s.messages)
  const currentMessage = useAppStore((s) => s.currentMessage)
  const scrollRef = useRef<HTMLDivElement>(null)
  const containerRef = useRef<HTMLElement | null>(null)
  const isNearBottom = useRef(true)
  const isProgrammaticScroll = useRef(false)

  useEffect(() => {
    const main = scrollRef.current?.closest('main')
    if (!main) return
    containerRef.current = main
    const handler = () => {
      if (isProgrammaticScroll.current) return
      isNearBottom.current = main.scrollHeight - main.scrollTop - main.clientHeight < 150
    }
    main.addEventListener('scroll', handler, { passive: true })
    return () => main.removeEventListener('scroll', handler)
  }, [])

  useEffect(() => {
    if (!isNearBottom.current || !containerRef.current) return
    isProgrammaticScroll.current = true
    containerRef.current.scrollTo({ top: containerRef.current.scrollHeight })
    requestAnimationFrame(() => { isProgrammaticScroll.current = false })
  }, [messages, currentMessage?.content, currentMessage?.execLog?.length, currentMessage?.segments?.length])

  return (
    <div ref={scrollRef} className="max-w-3xl mx-auto px-4 py-6 space-y-6">
      {messages.map((msg) => (
        <MessageBubble key={msg.id} message={msg} />
      ))}

      {currentMessage && (
        <div className="flex gap-3">
          <div className="shrink-0 mt-1"><BrandLogo size={28} /></div>
          <div className="min-w-0 max-w-[85%] space-y-1">
            <SegmentRenderer segments={currentMessage.segments} isStreaming={true} />
            {currentMessage.choices && <DatasetChoice choices={currentMessage.choices} messageId={currentMessage.id} />}

            {/* ALWAYS visible while stream is active */}
            <AgentActivity message={currentMessage} />
          </div>
        </div>
      )}
    </div>
  )
}
