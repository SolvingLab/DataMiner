import { useAppStore } from '@/store'
import { listSessions, getMessages, deleteSession } from '@/services/api'
import { Plus, Trash2, Clock, PanelLeftClose, MessageSquare, LogOut, LogIn, Search, X } from 'lucide-react'
import { useCallback, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { SessionInfo, SessionMessage } from '@/types'
import BrandLogo from './BrandLogo'
import BrandWordmark from './BrandWordmark'
import ScrollArea from './ScrollArea'
import { showToast } from './Toast'
import { confirm } from './ConfirmDialog'
import { Button } from './ui/button'
import { Separator } from './ui/separator'
import { Kbd } from './ui/kbd'
import { Skeleton } from './ui/skeleton'
import { cn } from '@/lib/utils'

function useRelativeTime() {
  const { i18n } = useTranslation()
  const rtf = useMemo(() => {
    try {
      return new Intl.RelativeTimeFormat(i18n.language === 'zh' ? 'zh-CN' : 'en', { numeric: 'auto' })
    } catch { return null }
  }, [i18n.language])

  return useCallback((iso: string): string => {
    try {
      const d = new Date(iso)
      const days = Math.floor((Date.now() - d.getTime()) / 86_400_000)
      if (rtf) {
        if (days === 0) return rtf.format(0, 'day')
        if (days < 30) return rtf.format(-days, 'day')
        const months = Math.floor(days / 30)
        return rtf.format(-months, 'month')
      }
      return `${d.getMonth() + 1}/${d.getDate()}`
    } catch {
      return ''
    }
  }, [rtf])
}

function SidebarSkeleton() {
  return (
    <div className="py-2 px-2 space-y-1.5">
      {Array.from({ length: 4 }).map((_, i) => (
        <div key={i} className="px-3 py-2.5 space-y-1.5">
          <Skeleton className="h-3.5 w-[70%]" style={{ width: `${55 + Math.random() * 35}%` }} />
          <Skeleton className="h-2.5 w-16" />
        </div>
      ))}
    </div>
  )
}

export default function Sidebar() {
  const { t } = useTranslation()
  const sessions = useAppStore((s) => s.sessions)
  const sessionId = useAppStore((s) => s.sessionId)
  const setSessions = useAppStore((s) => s.setSessions)
  const setSessionId = useAppStore((s) => s.setSessionId)
  const setMessages = useAppStore((s) => s.setMessages)
  const clearMessages = useAppStore((s) => s.clearMessages)
  const toggleSidebar = useAppStore((s) => s.toggleSidebar)
  const isMobile = useAppStore((s) => s.isMobile)
  const username = useAppStore((s) => s.username)
  const token = useAppStore((s) => s.token)
  const logout = useAppStore((s) => s.logout)
  const setShowLoginModal = useAppStore((s) => s.setShowLoginModal)
  const [loadingId, setLoadingId] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const abortRef = useRef<AbortController | null>(null)
  const formatDate = useRelativeTime()

  const filteredSessions = useMemo(() => {
    if (!searchQuery.trim()) return sessions
    const q = searchQuery.toLowerCase()
    return sessions.filter((s) => s.title.toLowerCase().includes(q))
  }, [sessions, searchQuery])

  const handleNewChat = () => {
    clearMessages()
    setSessionId(null)
    if (isMobile) useAppStore.getState().setSidebarOpen(false)
  }

  const handleSelectSession = async (session: SessionInfo) => {
    if (session.id === sessionId) return
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setLoadingId(session.id)

    try {
      setSessionId(session.id)
      const data = await getMessages(session.id, controller.signal)
      if (controller.signal.aborted) return

      const msgs = data.messages.map((m: SessionMessage) => ({
        id: `db-${m.id}`,
        role: m.role as 'user' | 'assistant',
        content: m.content,
        segments: [],
        events: [],
        codeBlocks: [],
        execLog: [],
        outputFiles: [],
        isExecuting: false,
        executingLanguage: null,
        timestamp: new Date(m.created_at).getTime(),
      }))
      setMessages(msgs)
      if (isMobile) useAppStore.getState().setSidebarOpen(false)
    } catch (err) {
      if (err instanceof Error && err.name === 'AbortError') return
      showToast(t('sidebar.toastLoadFailed'), 'error')
    } finally {
      setLoadingId(null)
    }
  }

  const handleDelete = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation()
    const confirmed = await confirm({
      title: t('sidebar.deleteTitle'),
      message: t('sidebar.deleteMessage'),
      confirmLabel: t('sidebar.deleteConfirm'),
      variant: 'danger',
    })
    if (!confirmed) return
    try {
      await deleteSession(id)
      setSessions(sessions.filter((s) => s.id !== id))
      if (id === sessionId) { clearMessages(); setSessionId(null) }
      showToast(t('sidebar.toastDeleted'), 'success')
    } catch {
      showToast(t('sidebar.toastDeleteFailed'), 'error')
    }
  }

  return (
    <nav
      data-slot="sidebar"
      className="h-full flex flex-col bg-white dark:bg-surface-950 border-r border-surface-200 dark:border-surface-800"
    >
      {/* Header */}
      <div data-slot="sidebar-header" className="px-4 py-3.5 shrink-0 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <BrandLogo size={24} />
          <BrandWordmark size="md" />
        </div>
        <Button variant="ghost" size="icon-xs" onClick={toggleSidebar} aria-label="Close sidebar">
          <PanelLeftClose size={15} />
        </Button>
      </div>

      {/* New Chat + Search */}
      <div data-slot="sidebar-actions" className="px-3 pb-2 shrink-0 space-y-2">
        <Button variant="dashed" size="sm" className="w-full relative" onClick={handleNewChat}>
          <Plus size={14} />
          {t('sidebar.newChat')}
          <Kbd className="absolute right-2.5">
            {/Mac|iPhone|iPad/.test(navigator.userAgent) ? '⌘N' : 'Ctrl+N'}
          </Kbd>
        </Button>
        {sessions.length > 5 && (
          <div className="relative">
            <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-surface-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t('sidebar.searchPlaceholder')}
              className="w-full h-8 pl-8 pr-7 rounded-lg bg-surface-100 dark:bg-surface-800/50 border border-transparent focus:border-brand-400 dark:focus:border-brand-600 text-xs text-surface-700 dark:text-surface-300 placeholder:text-surface-400 outline-none transition-colors"
            />
            {searchQuery && (
              <button onClick={() => setSearchQuery('')} className="absolute right-2 top-1/2 -translate-y-1/2 text-surface-400 hover:text-surface-600">
                <X size={12} />
              </button>
            )}
          </div>
        )}
      </div>

      <Separator className="mx-3" />

      {/* Session List */}
      <ScrollArea className="flex-1">
        <div data-slot="sidebar-content" className="py-2 px-2">
          {filteredSessions.length === 0 && sessions.length === 0 && (
            <div className="flex flex-col items-center gap-3 py-16 px-4 text-center">
              <div className="p-3 rounded-2xl bg-surface-100 dark:bg-surface-800">
                <MessageSquare size={20} className="text-surface-400" />
              </div>
              <p className="text-xs text-surface-400 dark:text-surface-500 leading-relaxed">{t('sidebar.emptyState')}</p>
            </div>
          )}

          {filteredSessions.length === 0 && sessions.length > 0 && searchQuery && (
            <div className="py-8 text-center">
              <p className="text-xs text-surface-400">{t('commandMenu.noResults')}</p>
            </div>
          )}

          {loadingId && !filteredSessions.some(s => s.id === loadingId) && <SidebarSkeleton />}

          {filteredSessions.map((session) => {
            const isActive = session.id === sessionId
            const isLoading = session.id === loadingId
            return (
              <div
                key={session.id}
                data-slot="sidebar-menu-item"
                data-active={isActive}
                onClick={() => handleSelectSession(session)}
                tabIndex={0}
                onKeyDown={(e) => { if (e.key === 'Enter') handleSelectSession(session) }}
                className={cn(
                  'group relative cursor-pointer rounded-xl px-3 py-2.5 mb-0.5 transition-all border',
                  isActive
                    ? 'bg-surface-100 dark:bg-surface-800 border-surface-200 dark:border-surface-700'
                    : 'hover:bg-surface-50 dark:hover:bg-surface-800/50 border-transparent',
                  isLoading && 'opacity-50',
                )}
              >
                <p className={cn(
                  'text-[13px] font-semibold leading-snug truncate pr-6',
                  isActive ? 'text-surface-900 dark:text-surface-100' : 'text-surface-600 dark:text-surface-400',
                )}>
                  {session.title}
                </p>
                <span className="flex items-center gap-1 text-[11px] text-surface-400 dark:text-surface-500 mt-1">
                  <Clock size={10} />
                  {formatDate(session.updated_at || session.created_at)}
                </span>
                <button
                  onClick={(e) => handleDelete(e, session.id)}
                  className="absolute top-2.5 right-2 p-1 rounded-lg opacity-0 group-hover:opacity-60 hover:!opacity-100 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-950/30 transition-all extend-touch-target"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            )
          })}
        </div>
      </ScrollArea>

      {/* Footer */}
      <div data-slot="sidebar-footer" className="px-3 py-3 shrink-0 border-t border-surface-200 dark:border-surface-800">
        {token ? (
          <Button variant="ghost" size="sm" className="w-full justify-between text-surface-500 hover:text-red-500" onClick={logout}>
            <span className="truncate">{username}</span>
            <LogOut size={14} />
          </Button>
        ) : (
          <Button variant="dashed" size="sm" className="w-full" onClick={() => setShowLoginModal(true)}>
            <LogIn size={14} />
            {t('auth.login')}
          </Button>
        )}
      </div>
    </nav>
  )
}
