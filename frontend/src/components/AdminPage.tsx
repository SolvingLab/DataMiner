import { useEffect, useState, useMemo } from 'react'
import { useTranslation } from 'react-i18next'
import {
  adminListUsers, adminDeleteUser, adminListSessions, adminDeleteSession,
  adminUpdateRole, adminResetPassword, adminGetStats, adminUpdateStatus, adminGetLogs,
} from '@/services/api'
import { confirm } from '@/components/ConfirmDialog'
import { showToast } from '@/components/Toast'
import type { AdminUser, AdminSession, AuditLog } from '@/types'
import {
  Trash2, ArrowLeft, ShieldCheck, ShieldOff, KeyRound, Users, MessageSquare,
  HardDrive, Hash, Search, Ban, CheckCircle,
} from 'lucide-react'

interface Stats {
  users: number
  sessions: number
  messages: number
  disk_bytes: number
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1048576) return `${(bytes / 1024).toFixed(1)} KB`
  if (bytes < 1073741824) return `${(bytes / 1048576).toFixed(1)} MB`
  return `${(bytes / 1073741824).toFixed(2)} GB`
}

export default function AdminPage({ onBack }: { onBack: () => void }) {
  const { t } = useTranslation()
  const [tab, setTab] = useState<'overview' | 'users' | 'sessions' | 'logs'>('overview')
  const [users, setUsers] = useState<AdminUser[]>([])
  const [sessions, setSessions] = useState<AdminSession[]>([])
  const [logs, setLogs] = useState<AuditLog[]>([])
  const [stats, setStats] = useState<Stats | null>(null)
  const [resetId, setResetId] = useState<string | null>(null)
  const [newPwd, setNewPwd] = useState('')
  const [userSearch, setUserSearch] = useState('')
  const [sessionSearch, setSessionSearch] = useState('')
  const [selectedUsers, setSelectedUsers] = useState<Set<string>>(new Set())
  const [selectedSessions, setSelectedSessions] = useState<Set<string>>(new Set())

  const loadAll = () => {
    adminListUsers().then((d) => setUsers(d.users)).catch(() => {})
    adminListSessions().then((d) => setSessions(d.sessions)).catch(() => {})
    adminGetStats().then(setStats).catch(() => {})
  }

  const loadLogs = () => {
    adminGetLogs().then((d) => setLogs(d.logs)).catch(() => {})
  }

  useEffect(() => { loadAll() }, [])
  useEffect(() => { if (tab === 'logs') loadLogs() }, [tab])

  // Filtered lists
  const filteredUsers = useMemo(() => {
    if (!userSearch.trim()) return users
    const q = userSearch.toLowerCase()
    return users.filter((u) => u.username.toLowerCase().includes(q))
  }, [users, userSearch])

  const filteredSessions = useMemo(() => {
    if (!sessionSearch.trim()) return sessions
    const q = sessionSearch.toLowerCase()
    return sessions.filter((s) =>
      s.title.toLowerCase().includes(q) || (s.username || '').toLowerCase().includes(q),
    )
  }, [sessions, sessionSearch])

  // Clear selections when search changes
  useEffect(() => { setSelectedUsers(new Set()) }, [userSearch])
  useEffect(() => { setSelectedSessions(new Set()) }, [sessionSearch])

  // ── Handlers ──

  const handleDeleteUser = async (id: string) => {
    const ok = await confirm({
      title: t('admin.confirmDeleteUser'),
      message: t('admin.confirmDeleteUserMsg'),
      confirmLabel: t('common.delete'),
      variant: 'danger',
    })
    if (!ok) return
    try {
      await adminDeleteUser(id)
      showToast(t('admin.userDeleted'), 'success')
      setSelectedUsers((prev) => { const n = new Set(prev); n.delete(id); return n })
      loadAll()
    } catch {
      showToast(t('admin.operationFailed'), 'error')
    }
  }

  const handleToggleRole = async (u: AdminUser) => {
    const next = u.role === 'admin' ? 'user' : 'admin'
    const ok = await confirm({
      title: t('admin.confirmRoleChange', { user: u.username, role: next }),
      message: t('admin.confirmRoleChangeMsg'),
    })
    if (!ok) return
    try {
      await adminUpdateRole(u.id, next)
      showToast(t('admin.roleUpdated'), 'success')
      loadAll()
    } catch {
      showToast(t('admin.operationFailed'), 'error')
    }
  }

  const handleResetPassword = async () => {
    if (!resetId || newPwd.length < 8) return
    try {
      await adminResetPassword(resetId, newPwd)
      setResetId(null)
      setNewPwd('')
      showToast(t('admin.passwordResetDone'), 'success')
    } catch {
      showToast(t('admin.operationFailed'), 'error')
    }
  }

  const handleToggleStatus = async (u: AdminUser) => {
    const next = u.status === 'disabled' ? 'active' : 'disabled'
    const ok = await confirm({
      title: next === 'disabled' ? t('admin.confirmDisable', { user: u.username }) : t('admin.confirmEnable', { user: u.username }),
      message: next === 'disabled' ? t('admin.confirmDisableMsg') : t('admin.confirmEnableMsg'),
      variant: next === 'disabled' ? 'danger' : 'default',
    })
    if (!ok) return
    try {
      await adminUpdateStatus(u.id, next)
      showToast(next === 'disabled' ? t('admin.userDisabled') : t('admin.userEnabled'), 'success')
      loadAll()
    } catch {
      showToast(t('admin.operationFailed'), 'error')
    }
  }

  const handleDeleteSession = async (id: string) => {
    const ok = await confirm({
      title: t('admin.confirmDeleteSession'),
      message: t('admin.confirmDeleteSessionMsg'),
      confirmLabel: t('common.delete'),
      variant: 'danger',
    })
    if (!ok) return
    try {
      await adminDeleteSession(id)
      showToast(t('admin.sessionDeleted'), 'success')
      setSelectedSessions((prev) => { const n = new Set(prev); n.delete(id); return n })
      loadAll()
    } catch {
      showToast(t('admin.operationFailed'), 'error')
    }
  }

  // ── Batch operations ──

  const handleBatchDeleteUsers = async () => {
    if (selectedUsers.size === 0) return
    const ok = await confirm({
      title: t('admin.confirmBatchDeleteUsers', { count: selectedUsers.size }),
      message: t('admin.confirmBatchDeleteUsersMsg'),
      confirmLabel: t('common.delete'),
      variant: 'danger',
    })
    if (!ok) return
    try {
      for (const id of selectedUsers) {
        await adminDeleteUser(id)
      }
      showToast(t('admin.batchDeleteDone', { count: selectedUsers.size }), 'success')
      setSelectedUsers(new Set())
      loadAll()
    } catch {
      showToast(t('admin.operationFailed'), 'error')
      loadAll()
    }
  }

  const handleBatchDeleteSessions = async () => {
    if (selectedSessions.size === 0) return
    const ok = await confirm({
      title: t('admin.confirmBatchDeleteSessions', { count: selectedSessions.size }),
      message: t('admin.confirmBatchDeleteSessionsMsg'),
      confirmLabel: t('common.delete'),
      variant: 'danger',
    })
    if (!ok) return
    try {
      for (const id of selectedSessions) {
        await adminDeleteSession(id)
      }
      showToast(t('admin.batchDeleteDone', { count: selectedSessions.size }), 'success')
      setSelectedSessions(new Set())
      loadAll()
    } catch {
      showToast(t('admin.operationFailed'), 'error')
      loadAll()
    }
  }

  // ── Selection helpers ──

  const toggleUserSelect = (id: string) => {
    setSelectedUsers((prev) => {
      const n = new Set(prev)
      n.has(id) ? n.delete(id) : n.add(id)
      return n
    })
  }

  const toggleAllUsers = () => {
    const selectable = filteredUsers.filter((u) => u.role !== 'admin')
    if (selectedUsers.size === selectable.length) {
      setSelectedUsers(new Set())
    } else {
      setSelectedUsers(new Set(selectable.map((u) => u.id)))
    }
  }

  const toggleSessionSelect = (id: string) => {
    setSelectedSessions((prev) => {
      const n = new Set(prev)
      n.has(id) ? n.delete(id) : n.add(id)
      return n
    })
  }

  const toggleAllSessions = () => {
    if (selectedSessions.size === filteredSessions.length) {
      setSelectedSessions(new Set())
    } else {
      setSelectedSessions(new Set(filteredSessions.map((s) => s.id)))
    }
  }

  const tabClass = (active: boolean) =>
    `px-4 py-2 text-sm font-medium rounded-lg transition-colors ${
      active
        ? 'bg-brand-500 text-white'
        : 'text-surface-500 hover:text-surface-700 dark:hover:text-surface-300 hover:bg-surface-100 dark:hover:bg-surface-800'
    }`

  const statusBadge = (status?: string) => {
    if (status === 'disabled') {
      return <span className="px-2 py-0.5 rounded text-xs bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300">{t('admin.statusDisabled')}</span>
    }
    return <span className="px-2 py-0.5 rounded text-xs bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300">{t('admin.statusActive')}</span>
  }

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-4xl mx-auto">
        {/* Header */}
        <div className="flex items-center gap-3 mb-6">
          <button onClick={onBack} className="p-1.5 rounded-lg hover:bg-surface-100 dark:hover:bg-surface-800 text-surface-500">
            <ArrowLeft size={18} />
          </button>
          <h1 className="text-lg font-bold text-surface-900 dark:text-surface-100">{t('admin.title')}</h1>
        </div>

        {/* Tabs */}
        <div className="flex gap-2 mb-6">
          <button className={tabClass(tab === 'overview')} onClick={() => setTab('overview')}>{t('admin.overview')}</button>
          <button className={tabClass(tab === 'users')} onClick={() => setTab('users')}>{t('admin.users')}</button>
          <button className={tabClass(tab === 'sessions')} onClick={() => setTab('sessions')}>{t('admin.sessions')}</button>
          <button className={tabClass(tab === 'logs')} onClick={() => setTab('logs')}>{t('admin.auditLogs')}</button>
        </div>

        {/* Overview Tab */}
        {tab === 'overview' && stats && (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {[
              { icon: Users, label: t('admin.totalUsers'), value: stats.users },
              { icon: Hash, label: t('admin.totalSessions'), value: stats.sessions },
              { icon: MessageSquare, label: t('admin.totalMessages'), value: stats.messages },
              { icon: HardDrive, label: t('admin.diskUsage'), value: formatBytes(stats.disk_bytes) },
            ].map((card) => (
              <div key={card.label} className="p-4 rounded-xl border border-surface-200 dark:border-surface-800 bg-surface-50 dark:bg-surface-900">
                <div className="flex items-center gap-2 text-surface-400 mb-2">
                  <card.icon size={16} />
                  <span className="text-xs">{card.label}</span>
                </div>
                <div className="text-2xl font-bold text-surface-900 dark:text-surface-100">{card.value}</div>
              </div>
            ))}
          </div>
        )}

        {/* Users Tab */}
        {tab === 'users' && renderUsersTab()}

        {/* Sessions Tab */}
        {tab === 'sessions' && renderSessionsTab()}

        {/* Audit Logs Tab */}
        {tab === 'logs' && renderLogsTab()}
      </div>
    </div>
  )

  function renderUsersTab() {
    return (
      <>
        {/* Search + batch actions */}
        <div className="flex items-center gap-3 mb-4">
          <div className="relative flex-1">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-surface-400" />
            <input
              type="text"
              value={userSearch}
              onChange={(e) => setUserSearch(e.target.value)}
              placeholder={t('admin.searchUsers')}
              className="w-full h-8 pl-8 pr-3 rounded-lg border border-surface-300 dark:border-surface-700 bg-white dark:bg-surface-800 text-sm outline-none focus:border-brand-500"
            />
          </div>
          {selectedUsers.size > 0 && (
            <button onClick={handleBatchDeleteUsers} className="px-3 h-8 rounded-lg bg-red-500 text-white text-sm hover:bg-red-600 whitespace-nowrap">
              {t('admin.deleteSelected', { count: selectedUsers.size })}
            </button>
          )}
        </div>

        {/* Password reset inline */}
        {resetId && (
          <div className="mb-4 p-4 rounded-xl border border-surface-200 dark:border-surface-800 bg-surface-50 dark:bg-surface-900 flex items-center gap-3">
            <span className="text-sm text-surface-600 dark:text-surface-400 whitespace-nowrap">
              {t('admin.resetPasswordFor', { user: users.find((u) => u.id === resetId)?.username })}
            </span>
            <input
              type="password"
              value={newPwd}
              onChange={(e) => setNewPwd(e.target.value)}
              placeholder={t('admin.newPassword')}
              className="flex-1 h-8 px-3 rounded-lg border border-surface-300 dark:border-surface-700 bg-white dark:bg-surface-800 text-sm outline-none focus:border-brand-500"
            />
            <button onClick={handleResetPassword} disabled={newPwd.length < 8} className="px-3 h-8 rounded-lg bg-brand-500 text-white text-sm disabled:opacity-40">
              {t('admin.resetConfirm')}
            </button>
            <button onClick={() => { setResetId(null); setNewPwd('') }} className="px-3 h-8 rounded-lg text-sm text-surface-500 hover:bg-surface-100 dark:hover:bg-surface-800">
              {t('common.cancel')}
            </button>
          </div>
        )}

        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-surface-200 dark:border-surface-700 text-left text-surface-500">
              <th className="py-2 pr-2 w-8">
                <input type="checkbox" checked={selectedUsers.size > 0 && selectedUsers.size === filteredUsers.filter((u) => u.role !== 'admin').length} onChange={toggleAllUsers} className="rounded" />
              </th>
              <th className="py-2 pr-4">{t('admin.username')}</th>
              <th className="py-2 pr-4">{t('admin.role')}</th>
              <th className="py-2 pr-4">{t('admin.status')}</th>
              <th className="py-2 pr-4">{t('admin.sessionCount')}</th>
              <th className="py-2 pr-4">{t('admin.messageCount')}</th>
              <th className="py-2 pr-4">{t('admin.createdAt')}</th>
              <th className="py-2 w-32">{t('admin.actions')}</th>
            </tr>
          </thead>
          <tbody>
            {filteredUsers.map((u) => (
              <tr key={u.id} className="border-b border-surface-100 dark:border-surface-800 text-surface-700 dark:text-surface-300">
                <td className="py-2 pr-2">
                  {u.role !== 'admin' && (
                    <input type="checkbox" checked={selectedUsers.has(u.id)} onChange={() => toggleUserSelect(u.id)} className="rounded" />
                  )}
                </td>
                <td className="py-2 pr-4">{u.username}</td>
                <td className="py-2 pr-4">
                  <span className={`px-2 py-0.5 rounded text-xs ${u.role === 'admin' ? 'bg-brand-100 text-brand-700 dark:bg-brand-900 dark:text-brand-300' : 'bg-surface-100 dark:bg-surface-800'}`}>
                    {u.role}
                  </span>
                </td>
                <td className="py-2 pr-4">{statusBadge(u.status)}</td>
                <td className="py-2 pr-4 text-center">{u.session_count ?? 0}</td>
                <td className="py-2 pr-4 text-center">{u.message_count ?? 0}</td>
                <td className="py-2 pr-4">{new Date(u.created_at).toLocaleDateString()}</td>
                <td className="py-2 flex items-center gap-1">
                  <button onClick={() => handleToggleRole(u)} className="p-1 rounded hover:bg-surface-100 dark:hover:bg-surface-800 text-surface-400" title={t('admin.toggleRole')}>
                    {u.role === 'admin' ? <ShieldOff size={14} /> : <ShieldCheck size={14} />}
                  </button>
                  <button onClick={() => { setResetId(u.id); setNewPwd('') }} className="p-1 rounded hover:bg-surface-100 dark:hover:bg-surface-800 text-surface-400" title={t('admin.resetPassword')}>
                    <KeyRound size={14} />
                  </button>
                  {u.role !== 'admin' && (
                    <>
                      <button onClick={() => handleToggleStatus(u)} className="p-1 rounded hover:bg-surface-100 dark:hover:bg-surface-800 text-surface-400" title={u.status === 'disabled' ? t('admin.enable') : t('admin.disable')}>
                        {u.status === 'disabled' ? <CheckCircle size={14} /> : <Ban size={14} />}
                      </button>
                      <button onClick={() => handleDeleteUser(u.id)} className="p-1 rounded hover:bg-red-50 dark:hover:bg-red-950/30 text-red-500" title={t('common.delete')}>
                        <Trash2 size={14} />
                      </button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </>
    )
  }

  function renderSessionsTab() {
    return (
      <>
        {/* Search + batch actions */}
        <div className="flex items-center gap-3 mb-4">
          <div className="relative flex-1">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-surface-400" />
            <input
              type="text"
              value={sessionSearch}
              onChange={(e) => setSessionSearch(e.target.value)}
              placeholder={t('admin.searchSessions')}
              className="w-full h-8 pl-8 pr-3 rounded-lg border border-surface-300 dark:border-surface-700 bg-white dark:bg-surface-800 text-sm outline-none focus:border-brand-500"
            />
          </div>
          {selectedSessions.size > 0 && (
            <button onClick={handleBatchDeleteSessions} className="px-3 h-8 rounded-lg bg-red-500 text-white text-sm hover:bg-red-600 whitespace-nowrap">
              {t('admin.deleteSelected', { count: selectedSessions.size })}
            </button>
          )}
        </div>

        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-surface-200 dark:border-surface-700 text-left text-surface-500">
              <th className="py-2 pr-2 w-8">
                <input type="checkbox" checked={selectedSessions.size > 0 && selectedSessions.size === filteredSessions.length} onChange={toggleAllSessions} className="rounded" />
              </th>
              <th className="py-2 pr-4">{t('admin.sessionTitle')}</th>
              <th className="py-2 pr-4">{t('admin.username')}</th>
              <th className="py-2 pr-4">{t('admin.updatedAt')}</th>
              <th className="py-2 w-16"></th>
            </tr>
          </thead>
          <tbody>
            {filteredSessions.map((s) => (
              <tr key={s.id} className="border-b border-surface-100 dark:border-surface-800 text-surface-700 dark:text-surface-300">
                <td className="py-2 pr-2">
                  <input type="checkbox" checked={selectedSessions.has(s.id)} onChange={() => toggleSessionSelect(s.id)} className="rounded" />
                </td>
                <td className="py-2 pr-4 max-w-[200px] truncate">{s.title}</td>
                <td className="py-2 pr-4">{s.username || '-'}</td>
                <td className="py-2 pr-4">{new Date(s.updated_at).toLocaleDateString()}</td>
                <td className="py-2">
                  <button onClick={() => handleDeleteSession(s.id)} className="p-1 rounded hover:bg-red-50 dark:hover:bg-red-950/30 text-red-500">
                    <Trash2 size={14} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </>
    )
  }

  function renderLogsTab() {
    const actionLabel = (action: string) => t(`admin.action_${action}`, { defaultValue: action })

    const targetLabel = (log: AuditLog) => {
      if (log.target_username) return log.target_username
      if (log.target_type === 'session' && log.target_id) return `${t('admin.sessions')} ${log.target_id.slice(0, 8)}`
      return log.target_id || '-'
    }

    const detailLabel = (log: AuditLog) => {
      if (!log.detail) return '-'
      const m = log.detail.match(/^(\w+)=(.+)$/)
      if (m) {
        const key = m[1], val = m[2]
        if (key === 'status') return val === 'disabled' ? t('admin.statusDisabled') : t('admin.statusActive')
        if (key === 'role') return val === 'admin' ? 'Admin' : 'User'
      }
      return log.detail
    }

    return (
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-surface-200 dark:border-surface-700 text-left text-surface-500">
            <th className="py-2 pr-4">{t('admin.logTime')}</th>
            <th className="py-2 pr-4">{t('admin.logAdmin')}</th>
            <th className="py-2 pr-4">{t('admin.logAction')}</th>
            <th className="py-2 pr-4">{t('admin.logTarget')}</th>
            <th className="py-2 pr-4">{t('admin.logDetail')}</th>
          </tr>
        </thead>
        <tbody>
          {logs.map((log) => (
            <tr key={log.id} className="border-b border-surface-100 dark:border-surface-800 text-surface-700 dark:text-surface-300">
              <td className="py-2 pr-4 whitespace-nowrap">{new Date(log.created_at).toLocaleString()}</td>
              <td className="py-2 pr-4">{log.admin_username || log.admin_id}</td>
              <td className="py-2 pr-4">
                <span className="px-2 py-0.5 rounded text-xs bg-surface-100 dark:bg-surface-800">{actionLabel(log.action)}</span>
              </td>
              <td className="py-2 pr-4">{targetLabel(log)}</td>
              <td className="py-2 pr-4 text-surface-500 text-xs">{detailLabel(log)}</td>
            </tr>
          ))}
          {logs.length === 0 && (
            <tr>
              <td colSpan={5} className="py-8 text-center text-surface-400">{t('admin.noLogs')}</td>
            </tr>
          )}
        </tbody>
      </table>
    )
  }
}
