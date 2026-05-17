import { useState, useCallback, useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { Check, ChevronRight, Database, CheckSquare, Square, X, ExternalLink } from 'lucide-react'
import { useAppStore } from '@/store'
import { useStreamChat } from '@/hooks/useStreamChat'
import type { UserChoiceData, ChoiceOption } from '@/types'
import { Button } from './ui/button'
import { Badge } from './ui/badge'
import { cn } from '@/lib/utils'

interface Props {
  choices: UserChoiceData
  messageId: string
}

function DetailModal({ option, isSelected, onToggle, onClose }: {
  option: ChoiceOption
  isSelected: boolean
  onToggle: () => void
  onClose: () => void
}) {
  const { t } = useTranslation()
  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', handler)
    return () => document.removeEventListener('keydown', handler)
  }, [onClose])

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="absolute inset-0 bg-black/30 dark:bg-black/50 backdrop-blur-sm" />
      <div
        className="relative bg-white dark:bg-surface-900 rounded-2xl shadow-elevation-4 max-w-lg w-full max-h-[80vh] overflow-y-auto motion-safe:animate-scale-in"
        onClick={(e) => e.stopPropagation()}
      >
        <Button variant="ghost" size="icon-xs" onClick={onClose} className="absolute top-3 right-3">
          <X size={16} />
        </Button>

        <div className="p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Database size={16} className="text-brand-500" />
            <span className="font-mono text-sm font-semibold text-brand-600 dark:text-brand-400">{option.id}</span>
          </div>

          <h3 className="text-base font-semibold text-surface-900 dark:text-surface-100 leading-snug pr-8">
            {option.title}
          </h3>

          {option.description && (
            <p className="text-sm text-surface-600 dark:text-surface-400 leading-relaxed">
              {option.description}
            </p>
          )}

          {option.tags && option.tags.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {option.tags.map((tag) => (
                <Badge key={tag} variant="secondary">{tag}</Badge>
              ))}
            </div>
          )}

          <div className="pt-2 flex items-center gap-3">
            <Button
              onClick={() => { onToggle(); if (!isSelected) onClose() }}
              variant={isSelected ? 'outline' : 'default'}
              className="flex-1"
            >
              {isSelected ? `✓ ${t('datasetChoice.alreadySelected')}` : t('datasetChoice.selectThis')}
            </Button>
            {option.id.startsWith('GSE') && (
              <a
                href={`https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=${option.id}`}
                target="_blank"
                rel="noopener noreferrer"
              >
                <Button variant="outline" size="icon">
                  <ExternalLink size={16} />
                </Button>
              </a>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

export default function DatasetChoice({ choices, messageId }: Props) {
  const { t } = useTranslation()
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [submitted, setSubmitted] = useState(!!choices.selected)
  const [detailOption, setDetailOption] = useState<ChoiceOption | null>(null)
  const status = useAppStore((s) => s.status)
  const isProcessing = status === 'processing' || status === 'connecting'
  const { send } = useStreamChat()

  const toggle = useCallback((id: string) => {
    if (submitted || isProcessing) return
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else {
        if (!choices.allow_multiple) next.clear()
        next.add(id)
      }
      return next
    })
  }, [submitted, isProcessing, choices.allow_multiple])

  const handleCardClick = useCallback((opt: ChoiceOption, e: React.MouseEvent) => {
    const target = e.target as HTMLElement
    if (target.closest('[data-checkbox]')) {
      toggle(opt.id)
    } else {
      setDetailOption(opt)
    }
  }, [toggle])

  const handleConfirm = useCallback(async () => {
    if (selected.size === 0 || submitted || isProcessing) return
    setSubmitted(true)

    const selectedOptions = choices.options.filter((o) => selected.has(o.id))
    const lines = selectedOptions.map((o) => `- **${o.id}**: ${o.title}`)
    const replyText = t('datasetChoice.replyTemplate', { datasets: lines.join('\n') })

    await send(replyText)
  }, [selected, submitted, isProcessing, choices, t, send])

  const finalSelected = choices.selected ?? (submitted ? Array.from(selected) : null)

  return (
    <div className="my-3 space-y-3">
      <p className="text-sm font-medium text-surface-700 dark:text-surface-300">
        {choices.question}
      </p>

      <div className="grid gap-2 sm:grid-cols-2">
        {choices.options.map((opt) => {
          const isSelected = finalSelected ? finalSelected.includes(opt.id) : selected.has(opt.id)
          const isDisabled = !!finalSelected || isProcessing

          return (
            <div
              key={opt.id}
              role="option"
              tabIndex={isDisabled ? -1 : 0}
              aria-selected={isSelected}
              onClick={(e) => !isDisabled && handleCardClick(opt, e)}
              onKeyDown={(e) => { if (!isDisabled && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); toggle(opt.id) } }}
              className={cn(
                'group relative text-left w-full p-3 rounded-xl border transition-all duration-150 cursor-pointer',
                isSelected
                  ? 'border-brand-400 bg-brand-50/60 dark:bg-brand-950/20 dark:border-brand-600 shadow-sm'
                  : isDisabled
                    ? 'border-surface-200 dark:border-surface-800 opacity-50 cursor-default'
                    : 'border-surface-200 dark:border-surface-800 hover:border-brand-300 dark:hover:border-brand-700 hover:bg-surface-50/60 dark:hover:bg-surface-800/40',
              )}
            >
              <div className="flex items-start gap-2.5">
                <div
                  data-checkbox
                  className={cn('mt-0.5 shrink-0 cursor-pointer', isSelected ? 'text-brand-500' : 'text-surface-400')}
                  onClick={(e) => { e.stopPropagation(); if (!isDisabled) toggle(opt.id) }}
                >
                  {choices.allow_multiple
                    ? (isSelected ? <CheckSquare size={16} /> : <Square size={16} />)
                    : (isSelected
                      ? <div className="w-4 h-4 rounded-full bg-brand-500 flex items-center justify-center"><Check size={10} className="text-white" /></div>
                      : <div className="w-4 h-4 rounded-full border-2 border-surface-300 dark:border-surface-600" />)}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-1.5">
                    <Database size={12} className="shrink-0 text-brand-500/70" />
                    <span className="text-xs font-mono text-brand-600 dark:text-brand-400">{opt.id}</span>
                  </div>
                  <p className="text-[13px] font-medium text-surface-800 dark:text-surface-200 mt-0.5 leading-snug line-clamp-2">
                    {opt.title}
                  </p>
                  {opt.tags && opt.tags.length > 0 && (
                    <div className="flex flex-wrap gap-1 mt-1.5">
                      {opt.tags.slice(0, 3).map((tag) => (
                        <Badge key={tag} variant="secondary" className="text-[10px] px-1.5 py-0">{tag}</Badge>
                      ))}
                      {(opt.tags.length > 3 || opt.description) && (
                        <span className="text-[10px] text-surface-400 self-center">…</span>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )
        })}
      </div>

      {!finalSelected && (
        <div className="flex items-center gap-2">
          <Button
            onClick={handleConfirm}
            disabled={selected.size === 0 || isProcessing}
            size="sm"
          >
            {t('datasetChoice.confirm')}
            {selected.size > 0 && <span className="text-brand-200 text-xs">({selected.size})</span>}
            <ChevronRight size={14} />
          </Button>
          {selected.size === 0 && (
            <span className="text-xs text-surface-400">{t('datasetChoice.hint')}</span>
          )}
        </div>
      )}

      {finalSelected && (
        <div className="flex items-center gap-1.5 text-xs text-brand-600 dark:text-brand-400">
          <Check size={13} />
          <span>{t('datasetChoice.selected', { count: finalSelected.length })}</span>
        </div>
      )}

      {detailOption && (
        <DetailModal
          option={detailOption}
          isSelected={selected.has(detailOption.id)}
          onToggle={() => toggle(detailOption.id)}
          onClose={() => setDetailOption(null)}
        />
      )}
    </div>
  )
}
