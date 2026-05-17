import { Toaster, toast } from 'sonner'
import { useAppStore } from '@/store'
import type { ToastVariant } from '@/types'

export function showToast(message: string, variant: ToastVariant = 'info', _duration = 4000) {
  switch (variant) {
    case 'success': toast.success(message, { duration: _duration }); break
    case 'error':   toast.error(message, { duration: _duration }); break
    case 'warning': toast.warning(message, { duration: _duration }); break
    default:        toast.info(message, { duration: _duration }); break
  }
}

export default function ToastContainer() {
  const darkMode = useAppStore((s) => s.darkMode)
  return (
    <Toaster
      position="top-center"
      theme={darkMode ? 'dark' : 'light'}
      toastOptions={{
        style: {
          '--normal-bg': 'var(--tw-color-surface-50, #fafbfc)',
          '--normal-text': 'var(--tw-color-surface-800, #151b23)',
          '--normal-border': 'var(--tw-color-surface-200, #e3e8ef)',
          borderRadius: '1rem',
          fontSize: '0.875rem',
          fontWeight: '500',
        } as React.CSSProperties,
      }}
      richColors
      closeButton
    />
  )
}
