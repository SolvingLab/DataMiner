import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useAppStore } from '@/store'
import { listSessions, getUsage } from '@/services/api'
import { useIsMobile } from '@/hooks/useIsMobile'
import type { UsageInfo } from '@/types'
import LoginPage from '@/components/LoginPage'
import Sidebar from '@/components/Sidebar'
import MessageList from '@/components/MessageList'
import ChatInput from '@/components/ChatInput'
import DataPanel from '@/components/DataPanel'
import WelcomeScreen from '@/components/WelcomeScreen'
import BrandLogo from '@/components/BrandLogo'
import ErrorBoundary from '@/components/ErrorBoundary'
import ResizeHandle from '@/components/ResizeHandle'
import ToastContainer from '@/components/Toast'
import ConfirmDialog from '@/components/ConfirmDialog'
import AdminPage from '@/components/AdminPage'
import CommandMenu from '@/components/CommandMenu'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Separator } from '@/components/ui/separator'
import { PanelLeftOpen, PanelRightOpen, Moon, Sun, UserCog } from 'lucide-react'

export default function App() {
  const { t, i18n } = useTranslation()
  const token = useAppStore((s) => s.token)
  const hasMessages = useAppStore((s) => s.messages.length > 0 || s.currentMessage !== null)
  const sidebarOpen = useAppStore((s) => s.sidebarOpen)
  const panelOpen = useAppStore((s) => s.panelOpen)
  const sidebarWidth = useAppStore((s) => s.sidebarWidth)
  const panelWidth = useAppStore((s) => s.panelWidth)
  const darkMode = useAppStore((s) => s.darkMode)
  const toggleSidebar = useAppStore((s) => s.toggleSidebar)
  const setSidebarOpen = useAppStore((s) => s.setSidebarOpen)
  const toggleDarkMode = useAppStore((s) => s.toggleDarkMode)
  const togglePanel = useAppStore((s) => s.togglePanel)
  const resizeSidebar = useAppStore((s) => s.resizeSidebar)
  const resizePanel = useAppStore((s) => s.resizePanel)
  const setSessions = useAppStore((s) => s.setSessions)
  const role = useAppStore((s) => s.role)
  const showLoginModal = useAppStore((s) => s.showLoginModal)
  const setShowLoginModal = useAppStore((s) => s.setShowLoginModal)
  const status = useAppStore((s) => s.status)

  const isMobile = useIsMobile()

  const [showAdmin, setShowAdmin] = useState(false)
  const [usage, setUsage] = useState<UsageInfo | null>(null)

  useEffect(() => {
    useAppStore.getState().setIsMobile(isMobile)
    if (isMobile) useAppStore.getState().setSidebarOpen(false)
  }, [isMobile])

  useEffect(() => {
    if (!token) return
    listSessions().then((data) => setSessions(data.sessions)).catch(() => {})
    getUsage().then(setUsage).catch(() => {})
  }, [token, setSessions])

  useEffect(() => {
    if (token && status === 'ready') {
      getUsage().then(setUsage).catch(() => {})
    }
  }, [token, status])

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'b') {
        e.preventDefault()
        toggleSidebar()
      }
      if ((e.ctrlKey || e.metaKey) && e.key === 'n') {
        e.preventDefault()
        const store = useAppStore.getState()
        store.clearMessages()
        store.setSessionId(null)
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [toggleSidebar])

  const renderMainContent = () => (
    <div className="flex-1 flex flex-col min-w-0 h-full">
      <main className="flex-1 overflow-y-auto" role="main">
        {hasMessages ? <MessageList /> : <WelcomeScreen />}
      </main>
      <Separator />
      <div className="shrink-0">
        <ChatInput />
      </div>
    </div>
  )

  return (
    <ErrorBoundary>
      <div className="h-screen flex flex-col overflow-hidden bg-white dark:bg-surface-950 transition-colors duration-300">
        {/* ── Header ── */}
        <header
          data-slot="header"
          className="h-header shrink-0 flex items-center justify-between px-4 border-b border-surface-200 dark:border-surface-800 bg-white dark:bg-surface-950 z-10"
        >
          <div className="flex items-center gap-3">
            {!sidebarOpen && (
              <Button variant="ghost" size="icon-sm" onClick={toggleSidebar} aria-label={t('app.openSidebar')}>
                <PanelLeftOpen size={18} />
              </Button>
            )}
            {!sidebarOpen && (
              <div className="flex items-center gap-2.5">
                <BrandLogo size={24} />
                <span className="text-sm font-bold text-surface-800 dark:text-surface-200">DataMiner</span>
              </div>
            )}
          </div>
          <div className="flex items-center gap-1">
            {!panelOpen && (
              <Button variant="ghost" size="icon-sm" onClick={togglePanel} aria-label={t('app.openFilesPanel')} title={t('app.openFilesPanel')}>
                <PanelRightOpen size={18} />
              </Button>
            )}
            {role === 'admin' && (
              <Button
                variant="ghost"
                size="icon-sm"
                onClick={() => setShowAdmin(!showAdmin)}
                aria-label="Admin"
                className={showAdmin ? 'text-brand-500 bg-brand-50 dark:bg-brand-950' : ''}
              >
                <UserCog size={18} />
              </Button>
            )}
            {usage && (
              <Badge
                variant={usage.remaining < 20 ? 'destructive' : 'secondary'}
                className="font-mono tabular-nums text-[10px]"
                title={`${usage.used}/${usage.limit} executions used today`}
              >
                {usage.remaining}
              </Badge>
            )}
            <Button
              variant="ghost"
              size="sm"
              onClick={() => i18n.changeLanguage(i18n.language === 'zh' ? 'en' : 'zh')}
              className="font-semibold"
            >
              {t('app.langSwitch')}
            </Button>
            <Button variant="ghost" size="icon-sm" onClick={toggleDarkMode} aria-label={darkMode ? 'Light mode' : 'Dark mode'}>
              {darkMode ? <Sun size={18} /> : <Moon size={18} />}
            </Button>
          </div>
        </header>

        {/* ── Mobile overlays ── */}
        {isMobile && sidebarOpen && (
          <div className="fixed inset-0 z-30 bg-black/40 backdrop-blur-sm motion-safe:animate-fade-in" onClick={() => setSidebarOpen(false)} />
        )}
        {isMobile && sidebarOpen && (
          <div className="fixed inset-y-0 left-0 z-40 w-72 shadow-elevation-4 motion-safe:animate-slide-in-left">
            <Sidebar />
          </div>
        )}
        {panelOpen && isMobile && (
          <>
            <div className="fixed inset-0 z-30 bg-black/40 backdrop-blur-sm motion-safe:animate-fade-in" onClick={togglePanel} />
            <div className="fixed inset-y-0 right-0 z-40 w-[85vw] max-w-md shadow-elevation-4 motion-safe:animate-slide-in-right">
              <ErrorBoundary><DataPanel /></ErrorBoundary>
            </div>
          </>
        )}

        {/* ── Desktop layout ── */}
        {!isMobile ? (
          <div className="flex-1 flex min-h-0">
            {sidebarOpen && (
              <>
                <div data-slot="sidebar-wrapper" className="shrink-0 overflow-hidden" style={{ width: sidebarWidth }}>
                  <Sidebar />
                </div>
                <ResizeHandle side="left" onResize={resizeSidebar} />
              </>
            )}
            <div className="flex-1 flex flex-col min-w-0">
              <ErrorBoundary>
                {showAdmin ? <AdminPage onBack={() => setShowAdmin(false)} /> : renderMainContent()}
              </ErrorBoundary>
            </div>
            {panelOpen && (
              <>
                <ResizeHandle side="right" onResize={resizePanel} />
                <div data-slot="panel-wrapper" className="shrink-0 overflow-hidden" style={{ width: panelWidth }}>
                  <ErrorBoundary><DataPanel /></ErrorBoundary>
                </div>
              </>
            )}
          </div>
        ) : (
          <div className="flex-1 flex min-h-0">
            <ErrorBoundary>
              {showAdmin ? <AdminPage onBack={() => setShowAdmin(false)} /> : renderMainContent()}
            </ErrorBoundary>
          </div>
        )}

        {showLoginModal && <LoginPage onBack={() => setShowLoginModal(false)} modal />}
        <CommandMenu />
        <ToastContainer />
        <ConfirmDialog />
      </div>
    </ErrorBoundary>
  )
}
