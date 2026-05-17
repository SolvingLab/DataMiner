import { useEffect, useCallback } from 'react'
import {
  X, Database, Dna, Users, BarChart3, FlaskConical,
  Microscope, ExternalLink, FileText, Layers, Box, Beaker,
  CheckCircle2, CircleDashed,
} from 'lucide-react'
import { Badge } from './ui/badge'
import { Button } from './ui/button'
import type { DatasetHit } from '@/types'
import { cn } from '@/lib/utils'

const SOURCE_URL: Record<string, (id: string) => string> = {
  geo: (id) => `https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=${id}`,
  cbioportal: (id) => `https://www.cbioportal.org/study/summary?id=${id}`,
  recount3: (id) => `https://jhubiostatistics.shinyapps.io/recount3-study-explorer/`,
}

const STD_INFO: Record<number, { label: string; description: string; color: string }> = {
  0: { label: 'Basic', description: 'ID only, no structured metadata', color: 'text-surface-400' },
  1: { label: 'Summary', description: 'Title, summary, basic fields extracted', color: 'text-amber-500' },
  2: { label: 'Phenotype', description: 'Sample-level phenotype data available', color: 'text-brand-500' },
  3: { label: 'Ontology', description: 'Disease/tissue mapped to ontology terms', color: 'text-emerald-500' },
}

const POOL_INFO: Record<string, { label: string; icon: typeof CheckCircle2; color: string }> = {
  cached: { label: 'Cached — ready for instant access', icon: CheckCircle2, color: 'text-emerald-500' },
  not_cached: { label: 'Not cached — will be fetched on demand', icon: CircleDashed, color: 'text-surface-400' },
}

function MetaRow({ icon: Icon, label, value, color }: {
  icon: typeof Dna; label: string; value: string | number; color?: string
}) {
  if (!value && value !== 0) return null
  return (
    <div className="flex items-center gap-2.5 py-1.5">
      <Icon size={14} className={cn('shrink-0', color || 'text-surface-400')} />
      <span className="text-xs text-surface-500 dark:text-surface-400 min-w-[80px]">{label}</span>
      <span className="text-sm text-surface-800 dark:text-surface-200">{typeof value === 'number' ? value.toLocaleString() : value}</span>
    </div>
  )
}

function TagSection({ icon: Icon, label, items, color }: {
  icon: typeof FlaskConical; label: string; items: string[]; color: string
}) {
  if (!items.length) return null
  return (
    <div className="space-y-1.5">
      <div className="flex items-center gap-1.5 text-xs text-surface-500 dark:text-surface-400">
        <Icon size={12} />
        <span>{label}</span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {items.map((item, i) => (
          <Badge key={`${label}-${i}`} variant="secondary" className={cn('text-[11px]', color)}>
            {item}
          </Badge>
        ))}
      </div>
    </div>
  )
}

interface Props {
  dataset: DatasetHit
  onClose: () => void
}

export default function DatasetDetailPanel({ dataset, onClose }: Props) {
  const handleEsc = useCallback((e: KeyboardEvent) => {
    if (e.key === 'Escape') onClose()
  }, [onClose])

  useEffect(() => {
    document.addEventListener('keydown', handleEsc)
    return () => document.removeEventListener('keydown', handleEsc)
  }, [handleEsc])

  const externalUrl = SOURCE_URL[dataset.source]?.(dataset.source_id)
  const std = STD_INFO[dataset.standardization_level] ?? STD_INFO[0]
  const pool = POOL_INFO[dataset.pool_status] ?? POOL_INFO['not_cached']
  const PoolIcon = pool.icon

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="absolute inset-0 bg-black/30 dark:bg-black/50 backdrop-blur-sm" />
      <div
        className="relative bg-white dark:bg-surface-900 rounded-2xl shadow-elevation-4 max-w-xl w-full max-h-[85vh] overflow-y-auto motion-safe:animate-scale-in"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Close button */}
        <Button variant="ghost" size="icon-xs" onClick={onClose} className="absolute top-3 right-3 z-10">
          <X size={16} />
        </Button>

        <div className="p-5 space-y-5">
          {/* Header */}
          <div className="space-y-2 pr-8">
            <div className="flex items-center gap-2 flex-wrap">
              <Database size={16} className="text-brand-500" />
              <span className="font-mono text-sm font-semibold text-brand-600 dark:text-brand-400">
                {dataset.source_id}
              </span>
              <Badge variant="secondary" className="text-[10px]">{dataset.source}</Badge>
            </div>
            <h3 className="text-base font-semibold text-surface-900 dark:text-surface-100 leading-snug">
              {dataset.title || 'Untitled'}
            </h3>
          </div>

          {/* Summary */}
          {dataset.summary && (
            <p className="text-sm text-surface-600 dark:text-surface-400 leading-relaxed">
              {dataset.summary}
            </p>
          )}

          {/* Divider */}
          <div className="border-t border-surface-100 dark:border-surface-800" />

          {/* Metadata grid */}
          <div className="space-y-0.5">
            <MetaRow icon={Dna} label="Organism" value={dataset.organism} />
            <MetaRow icon={Users} label="Samples" value={dataset.n_samples} />
            <MetaRow icon={BarChart3} label="Data type" value={dataset.data_type} />
            <MetaRow icon={FileText} label="Platform" value={dataset.platform} />
            <MetaRow icon={Beaker} label="Study type" value={dataset.study_type} />
            {dataset.comparison && (
              <MetaRow icon={Layers} label="Comparison" value={dataset.comparison} />
            )}
            {dataset.gene_id_type && (
              <MetaRow icon={Box} label="Gene IDs" value={dataset.gene_id_type} />
            )}
          </div>

          {/* Data availability */}
          <div className="space-y-1.5">
            <span className="text-xs text-surface-500 dark:text-surface-400">Data availability</span>
            <div className="flex flex-wrap gap-2">
              {dataset.has_expression && <Badge variant="success">Expression</Badge>}
              {dataset.has_clinical && <Badge variant="success">Clinical</Badge>}
              {dataset.has_survival && <Badge variant="success">Survival</Badge>}
              {dataset.has_mutation && <Badge variant="success">Mutation</Badge>}
              {!dataset.has_expression && !dataset.has_clinical && !dataset.has_survival && !dataset.has_mutation && (
                <span className="text-xs text-surface-400">No structured data flags</span>
              )}
            </div>
          </div>

          {/* Disease / Tissue tags */}
          <TagSection icon={FlaskConical} label="Diseases" items={dataset.diseases} color="text-red-600 dark:text-red-400" />
          <TagSection icon={Microscope} label="Tissues" items={dataset.tissues} color="text-teal-600 dark:text-teal-400" />

          {/* Standardization + Cache status */}
          <div className="border-t border-surface-100 dark:border-surface-800 pt-4 space-y-2">
            <div className="flex items-center gap-2">
              <Layers size={14} className={std.color} />
              <span className="text-sm font-medium text-surface-700 dark:text-surface-300">
                Standardization: {std.label}
              </span>
            </div>
            <p className="text-xs text-surface-400 ml-[22px]">{std.description}</p>

            <div className="flex items-center gap-2 mt-2">
              <PoolIcon size={14} className={pool.color} />
              <span className="text-xs text-surface-500 dark:text-surface-400">{pool.label}</span>
            </div>
          </div>

          {/* Actions */}
          <div className="flex items-center gap-3 pt-2">
            {externalUrl && (
              <a href={externalUrl} target="_blank" rel="noopener noreferrer" className="flex-1">
                <Button variant="outline" className="w-full gap-2">
                  <ExternalLink size={14} />
                  View on {dataset.source === 'geo' ? 'GEO' : dataset.source === 'cbioportal' ? 'cBioPortal' : dataset.source}
                </Button>
              </a>
            )}
            <Button variant="ghost" onClick={onClose}>
              Close
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}
