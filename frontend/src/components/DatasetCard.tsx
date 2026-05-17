import { memo } from 'react'
import { Database, Dna, Users, FlaskConical, Microscope, Heart, BarChart3, ExternalLink } from 'lucide-react'
import { Badge } from './ui/badge'
import type { DatasetHit } from '@/types'
import { cn } from '@/lib/utils'

const SOURCE_STYLE: Record<string, { bg: string; text: string; label: string }> = {
  geo: { bg: 'bg-blue-500/10', text: 'text-blue-600 dark:text-blue-400', label: 'GEO' },
  recount3: { bg: 'bg-violet-500/10', text: 'text-violet-600 dark:text-violet-400', label: 'recount3' },
  cbioportal: { bg: 'bg-emerald-500/10', text: 'text-emerald-600 dark:text-emerald-400', label: 'cBioPortal' },
  datahub: { bg: 'bg-amber-500/10', text: 'text-amber-600 dark:text-amber-400', label: 'DataHub' },
  cellxgene: { bg: 'bg-pink-500/10', text: 'text-pink-600 dark:text-pink-400', label: 'CellxGENE' },
}

const STD_LABELS: Record<number, { label: string; variant: 'success' | 'warning' | 'secondary' | 'default' }> = {
  0: { label: 'Basic', variant: 'secondary' },
  1: { label: 'Summary', variant: 'warning' },
  2: { label: 'Phenotype', variant: 'default' },
  3: { label: 'Ontology', variant: 'success' },
}

function getGeoUrl(source: string, sourceId: string): string | null {
  if (source === 'geo') return `https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=${sourceId}`
  if (source === 'cbioportal') return `https://www.cbioportal.org/study/summary?id=${sourceId}`
  return null
}

function DatasetCard({ dataset, onSelect }: { dataset: DatasetHit; onSelect?: (d: DatasetHit) => void }) {
  const src = SOURCE_STYLE[dataset.source] ?? { bg: 'bg-surface-100', text: 'text-surface-600 dark:text-surface-400', label: dataset.source }
  const std = STD_LABELS[dataset.standardization_level] ?? STD_LABELS[0]
  const url = getGeoUrl(dataset.source, dataset.source_id)

  return (
    <div
      role={onSelect ? 'button' : undefined}
      tabIndex={onSelect ? 0 : undefined}
      onClick={() => onSelect?.(dataset)}
      onKeyDown={(e) => { if (onSelect && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); onSelect(dataset) } }}
      className={cn(
        'group relative p-3.5 rounded-xl border transition-all duration-150',
        'border-surface-200/80 dark:border-surface-700/60',
        'bg-white dark:bg-surface-900/30',
        'hover:border-brand-300/60 dark:hover:border-brand-600/50 hover:shadow-sm',
        onSelect && 'cursor-pointer',
      )}>
      <div className="flex items-start gap-3">
        <div className={cn('shrink-0 w-9 h-9 rounded-lg flex items-center justify-center', src.bg)}>
          <Database size={16} className={src.text} />
        </div>

        <div className="flex-1 min-w-0 space-y-1.5">
          {/* Header: source_id + source badge */}
          <div className="flex items-center gap-2 flex-wrap">
            <span className={cn('font-mono text-xs font-semibold', src.text)}>
              {dataset.source_id}
            </span>
            <span className={cn('text-[10px] font-medium px-1.5 py-0.5 rounded-md', src.bg, src.text)}>
              {src.label}
            </span>
            <Badge variant={std.variant} className="text-[10px] px-1.5 py-0">
              {std.label}
            </Badge>
            {url && (
              <a
                href={url}
                target="_blank"
                rel="noopener noreferrer"
                className="ml-auto opacity-0 group-hover:opacity-100 transition-opacity"
                onClick={(e) => e.stopPropagation()}
              >
                <ExternalLink size={12} className="text-surface-400 hover:text-brand-500" />
              </a>
            )}
          </div>

          {/* Title */}
          <p className="text-[13px] font-medium text-surface-800 dark:text-surface-200 leading-snug line-clamp-2">
            {dataset.title || 'Untitled'}
          </p>

          {/* Meta row */}
          <div className="flex items-center gap-3 text-[11px] text-surface-500 dark:text-surface-400 flex-wrap">
            {dataset.organism && (
              <span className="flex items-center gap-1">
                <Dna size={11} className="shrink-0" />
                {dataset.organism}
              </span>
            )}
            {dataset.n_samples > 0 && (
              <span className="flex items-center gap-1">
                <Users size={11} className="shrink-0" />
                {dataset.n_samples.toLocaleString()} samples
              </span>
            )}
            {dataset.data_type && (
              <span className="flex items-center gap-1">
                <BarChart3 size={11} className="shrink-0" />
                {dataset.data_type}
              </span>
            )}
            {dataset.has_survival && (
              <span className="flex items-center gap-1 text-emerald-500">
                <Heart size={11} className="shrink-0" />
                Survival
              </span>
            )}
          </div>

          {/* Disease / Tissue tags */}
          {(dataset.diseases.length > 0 || dataset.tissues.length > 0) && (
            <div className="flex flex-wrap gap-1 pt-0.5">
              {dataset.diseases.slice(0, 3).map((d, idx) => (
                <span key={`d-${idx}`} className="inline-flex items-center gap-0.5 text-[10px] px-1.5 py-0.5 rounded-md bg-red-500/8 text-red-600 dark:text-red-400">
                  <FlaskConical size={9} className="shrink-0" />
                  {d}
                </span>
              ))}
              {dataset.tissues.slice(0, 3).map((t, idx) => (
                <span key={`t-${idx}`} className="inline-flex items-center gap-0.5 text-[10px] px-1.5 py-0.5 rounded-md bg-teal-500/8 text-teal-600 dark:text-teal-400">
                  <Microscope size={9} className="shrink-0" />
                  {t}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

export default memo(DatasetCard)
