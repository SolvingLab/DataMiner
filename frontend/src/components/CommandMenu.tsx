import { useEffect, useState, useCallback } from 'react'
import { Command } from 'cmdk'
import { useTranslation } from 'react-i18next'
import { useAppStore } from '@/store'
import { getMessages } from '@/services/api'
import { showToast } from './Toast'
import { Kbd } from './ui/kbd'
import type { SessionMessage } from '@/types'
import {
  Search, MessageSquarePlus, PanelLeftOpen, PanelLeftClose,
  PanelRightOpen, PanelRightClose, Moon, Sun, Languages,
} from 'lucide-react'

export default function CommandMenu() {
  const { t, i18n } = useTranslation()
  const [open, setOpen] = useState(false)
  const sessions = useAppStore((s) => s.sessions)
  const sidebarOpen = useAppStore((s) => s.sidebarOpen)
  const panelOpen = useAppStore((s) => s.panelOpen)
  const darkMode = useAppStore((s) => s.darkMode)

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.key === 'k' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault()
        setOpen((prev) => !prev)
      }
      if (e.key === '.' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault()
        useAppStore.getState().togglePanel()
      }
    }
    document.addEventListener('keydown', down)
    return () => document.removeEventListener('keydown', down)
  }, [])

  const runAction = useCallback((action: () => void) => {
    action()
    setOpen(false)
  }, [])

  const handleNewChat = useCallback(() => {
    const store = useAppStore.getState()
    store.clearMessages()
    store.setSessionId(null)
  }, [])

  const handleSwitchSession = useCallback(async (sid: string) => {
    const store = useAppStore.getState()
    if (sid === store.sessionId) return
    store.setSessionId(sid)
    try {
      const data = await getMessages(sid)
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
      store.setMessages(msgs)
    } catch {
      showToast(t('sidebar.toastLoadFailed'), 'error')
    }
  }, [t])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50">
      <div className="absolute inset-0 bg-black/40 backdrop-blur-sm motion-safe:animate-fade-in" onClick={() => setOpen(false)} />
      <div className="relative mx-auto mt-[15vh] max-w-lg w-[calc(100%-2rem)] motion-safe:animate-slide-up">
        <Command
          className="rounded-2xl border border-surface-200 dark:border-surface-700 bg-white dark:bg-surface-900 shadow-elevation-4 overflow-hidden"
          loop
        >
          <div className="flex items-center gap-2 px-4 border-b border-surface-200 dark:border-surface-700">
            <Search size={16} className="text-surface-400 shrink-0" />
            <Command.Input
              placeholder={t('commandMenu.placeholder')}
              className="flex-1 h-12 bg-transparent outline-none text-sm text-surface-900 dark:text-surface-100 placeholder:text-surface-400"
            />
            <Kbd>esc</Kbd>
          </div>
          <Command.List className="max-h-72 overflow-y-auto p-2">
            <Command.Empty className="py-6 text-center text-sm text-surface-400">
              {t('commandMenu.noResults')}
            </Command.Empty>

            <Command.Group heading={t('commandMenu.actions')} className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:text-surface-400">
              <CommandItem icon={<MessageSquarePlus size={16} />} onSelect={() => runAction(handleNewChat)} shortcut="⌘N">
                {t('commandMenu.newChat')}
              </CommandItem>
              <CommandItem icon={sidebarOpen ? <PanelLeftClose size={16} /> : <PanelLeftOpen size={16} />} onSelect={() => runAction(useAppStore.getState().toggleSidebar)} shortcut="⌘B">
                {sidebarOpen ? t('commandMenu.closeSidebar') : t('commandMenu.openSidebar')}
              </CommandItem>
              <CommandItem icon={panelOpen ? <PanelRightClose size={16} /> : <PanelRightOpen size={16} />} onSelect={() => runAction(useAppStore.getState().togglePanel)} shortcut="⌘.">
                {panelOpen ? t('commandMenu.closePanel') : t('commandMenu.openPanel')}
              </CommandItem>
              <CommandItem icon={darkMode ? <Sun size={16} /> : <Moon size={16} />} onSelect={() => runAction(useAppStore.getState().toggleDarkMode)}>
                {darkMode ? t('commandMenu.lightMode') : t('commandMenu.darkMode')}
              </CommandItem>
              <CommandItem icon={<Languages size={16} />} onSelect={() => runAction(() => i18n.changeLanguage(i18n.language === 'zh' ? 'en' : 'zh'))}>
                {t('commandMenu.switchLang')}
              </CommandItem>
            </Command.Group>

            {sessions.length > 0 && (
              <Command.Group heading={t('commandMenu.sessions')} className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:text-surface-400">
                {sessions.slice(0, 10).map((s) => (
                  <CommandItem key={s.id} onSelect={() => runAction(() => handleSwitchSession(s.id))}>
                    {s.title}
                  </CommandItem>
                ))}
              </Command.Group>
            )}
          </Command.List>
        </Command>
      </div>
    </div>
  )
}

function CommandItem({
  children,
  icon,
  shortcut,
  onSelect,
}: {
  children: React.ReactNode
  icon?: React.ReactNode
  shortcut?: string
  onSelect: () => void
}) {
  return (
    <Command.Item
      onSelect={onSelect}
      className="flex items-center gap-2.5 px-2 py-2 rounded-lg text-sm text-surface-700 dark:text-surface-300 cursor-pointer data-[selected=true]:bg-brand-50 dark:data-[selected=true]:bg-brand-950/30 data-[selected=true]:text-brand-700 dark:data-[selected=true]:text-brand-300 transition-colors"
    >
      {icon && <span className="shrink-0 text-surface-400">{icon}</span>}
      <span className="flex-1 truncate">{children}</span>
      {shortcut && <Kbd>{shortcut}</Kbd>}
    </Command.Item>
  )
}
