import { memo, useState, useCallback } from 'react'
import { Search, ChevronDown, ChevronUp, Sparkles } from 'lucide-react'
import DatasetCard from './DatasetCard'
import DatasetDetailPanel from './DatasetDetailPanel'
import type { SearchResultData, DatasetHit } from '@/types'

interface Props {
  data: SearchResultData
  isRecommendation?: boolean
}

const INITIAL_SHOW = 5

function DatasetList({ data, isRecommendation }: Props) {
  const [expanded, setExpanded] = useState(false)
  const [selected, setSelected] = useState<DatasetHit | null>(null)
  const { datasets, total_count, query } = data

  const handleSelect = useCallback((ds: DatasetHit) => setSelected(ds), [])
  const handleClose = useCallback(() => setSelected(null), [])

  if (datasets.length === 0) return null

  const visible = expanded ? datasets : datasets.slice(0, INITIAL_SHOW)
  const hasMore = datasets.length > INITIAL_SHOW

  return (
    <div className="my-3 space-y-2">
      {/* Header */}
      <div className="flex items-center gap-2 text-xs text-surface-500 dark:text-surface-400">
        {isRecommendation ? (
          <Sparkles size={13} className="text-amber-500 shrink-0" />
        ) : (
          <Search size={13} className="text-brand-500 shrink-0" />
        )}
        <span className="font-medium">
          {isRecommendation ? 'Related datasets' : `Found ${total_count.toLocaleString()} datasets`}
        </span>
        {query && !isRecommendation && (
          <span className="text-surface-400 truncate max-w-[200px]">
            · "{query}"
          </span>
        )}
      </div>

      {/* Cards */}
      <div className="grid gap-2">
        {visible.map((ds) => (
          <DatasetCard key={ds.id} dataset={ds} onSelect={handleSelect} />
        ))}
      </div>

      {/* Expand/Collapse */}
      {hasMore && (
        <button
          onClick={() => setExpanded(!expanded)}
          className="flex items-center gap-1.5 text-xs text-brand-500 hover:text-brand-600 dark:hover:text-brand-400 transition-colors py-1"
        >
          {expanded ? (
            <>
              <ChevronUp size={13} />
              Show less
            </>
          ) : (
            <>
              <ChevronDown size={13} />
              Show {datasets.length - INITIAL_SHOW} more
            </>
          )}
        </button>
      )}

      {/* Detail modal */}
      {selected && <DatasetDetailPanel dataset={selected} onClose={handleClose} />}
    </div>
  )
}

export default memo(DatasetList)
