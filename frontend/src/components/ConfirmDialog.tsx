import { useEffect, useState, useCallback, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { Drawer } from 'vaul'
import { AlertTriangle } from 'lucide-react'
import { useAppStore } from '@/store'
import { Button } from './ui/button'

interface ConfirmOptions {
  title: string
  message: string
  confirmLabel?: string
  cancelLabel?: string
  variant?: 'danger' | 'default'
}

type ConfirmResolver = (confirmed: boolean) => void

let showFn: ((opts: ConfirmOptions) => Promise<boolean>) | null = null

export function confirm(opts: ConfirmOptions): Promise<boolean> {
  if (!showFn) return Promise.resolve(false)
  return showFn(opts)
}

export default function ConfirmDialog() {
  const { t } = useTranslation()
  const [options, setOptions] = useState<ConfirmOptions | null>(null)
  const resolverRef = useRef<ConfirmResolver | null>(null)
  const dialogRef = useRef<HTMLDivElement>(null)
  const isMobile = useAppStore((s) => s.isMobile)

  showFn = useCallback((opts: ConfirmOptions) => {
    return new Promise<boolean>((resolve) => {
      resolverRef.current = resolve
      setOptions(opts)
    })
  }, [])

  const handleClose = useCallback((confirmed: boolean) => {
    resolverRef.current?.(confirmed)
    resolverRef.current = null
    setOptions(null)
  }, [])

  useEffect(() => {
    if (!options) return
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') handleClose(false)
      if (e.key === 'Enter') handleClose(true)
    }
    window.addEventListener('keydown', handler)
    dialogRef.current?.focus()
    return () => window.removeEventListener('keydown', handler)
  }, [options, handleClose])

  if (!options) return null

  const isDanger = options.variant === 'danger'

  const content = (
    <>
      <div className="flex items-start gap-3.5">
        {isDanger && (
          <div className="shrink-0 w-10 h-10 rounded-xl bg-red-500/[0.08] dark:bg-red-400/[0.1] flex items-center justify-center">
            <AlertTriangle size={20} className="text-red-500 dark:text-red-400" />
          </div>
        )}
        <div>
          <h3 id="confirm-title" className="font-bold font-display text-surface-900 dark:text-surface-100">
            {options.title}
          </h3>
          <p id="confirm-msg" className="text-sm text-surface-500 dark:text-surface-400 mt-1 leading-relaxed">
            {options.message}
          </p>
        </div>
      </div>
      <div className="flex justify-end gap-2.5 mt-5">
        <Button variant="ghost" onClick={() => handleClose(false)}>
          {options.cancelLabel || t('confirmDialog.defaultCancel')}
        </Button>
        <Button
          variant={isDanger ? 'destructive' : 'default'}
          onClick={() => handleClose(true)}
        >
          {options.confirmLabel || t('confirmDialog.defaultConfirm')}
        </Button>
      </div>
    </>
  )

  if (isMobile) {
    return (
      <Drawer.Root open onOpenChange={(open) => { if (!open) handleClose(false) }}>
        <Drawer.Portal>
          <Drawer.Overlay className="fixed inset-0 z-[60] bg-black/40 backdrop-blur-sm" />
          <Drawer.Content
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="confirm-title"
            aria-describedby="confirm-msg"
            className="fixed inset-x-0 bottom-0 z-[60] mt-24 flex h-auto flex-col rounded-t-2xl border-t border-surface-200 dark:border-surface-700 bg-white dark:bg-surface-900"
          >
            <div className="mx-auto mt-3 h-1.5 w-12 rounded-full bg-surface-300 dark:bg-surface-600" />
            <div className="p-6">{content}</div>
          </Drawer.Content>
        </Drawer.Portal>
      </Drawer.Root>
    )
  }

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 backdrop-blur-md motion-safe:animate-fade-in overscroll-contain"
      onClick={() => handleClose(false)}
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        aria-describedby="confirm-msg"
        className="bg-white/95 dark:bg-surface-900/95 glass rounded-2xl shadow-elevation-4 max-w-sm w-full mx-4 p-6 outline-none motion-safe:animate-scale-in"
        onClick={(e) => e.stopPropagation()}
      >
        {content}
      </div>
    </div>
  )
}
