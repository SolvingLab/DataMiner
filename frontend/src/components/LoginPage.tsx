import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useAppStore } from '@/store'
import { authLogin, authRegister } from '@/services/api'
import BrandLogo from './BrandLogo'
import { Button } from './ui/button'
import { Input } from './ui/input'

interface LoginPageProps {
  onBack?: () => void
  modal?: boolean
}

export default function LoginPage({ onBack, modal }: LoginPageProps) {
  const { t } = useTranslation()
  const login = useAppStore((s) => s.login)
  const [isRegister, setIsRegister] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!username.trim() || !password.trim()) return
    setError('')
    setLoading(true)
    try {
      const fn = isRegister ? authRegister : authLogin
      const res = await fn(username.trim(), password)
      login(res.token, res.username)
    } catch (err) {
      const msg = (err as Error).message
      if (msg.includes('409')) setError(t('auth.userExists'))
      else if (msg.includes('disabled')) setError(t('auth.accountDisabled'))
      else if (msg.includes('401')) setError(t('auth.invalidCredentials'))
      else setError(t('auth.error'))
    } finally {
      setLoading(false)
    }
  }

  const form = (
    <form
      onSubmit={handleSubmit}
      onClick={modal ? (e) => e.stopPropagation() : undefined}
      className={`w-full max-w-sm mx-4 p-8 rounded-2xl bg-white dark:bg-surface-900 shadow-elevation-3 border border-surface-200 dark:border-surface-800${modal ? ' motion-safe:animate-slide-up' : ''}`}
    >
      <div className="flex flex-col items-center gap-2 mb-8">
        <BrandLogo size={40} />
        <span className="text-lg font-bold font-display tracking-tight bg-gradient-to-r from-emerald-400 via-teal-500 to-cyan-500 bg-clip-text text-transparent">
          {t('common.brandName')}
        </span>
      </div>

      {error && (
        <div className="mb-4 p-3 rounded-lg bg-red-50 dark:bg-red-950/30 text-red-600 dark:text-red-400 text-sm text-center">
          {error}
        </div>
      )}

      <div className="space-y-4">
        <Input
          type="text"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          placeholder={t('auth.username')}
          autoFocus
          autoComplete="new-password"
        />
        <Input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder={t('auth.password')}
          autoComplete="new-password"
        />
      </div>

      <Button type="submit" disabled={loading} className="w-full mt-6 bg-gradient-to-r from-teal-500 to-cyan-500 hover:opacity-90">
        {loading ? '...' : isRegister ? t('auth.register') : t('auth.login')}
      </Button>

      <p className="mt-4 text-center text-xs text-surface-400">
        <Button variant="link" size="xs" onClick={() => { setIsRegister(!isRegister); setError('') }} type="button">
          {isRegister ? t('auth.switchToLogin') : t('auth.switchToRegister')}
        </Button>
      </p>

      {onBack && (
        <p className="mt-3 text-center text-xs">
          <Button variant="link" size="xs" onClick={onBack} type="button" className="text-surface-400 hover:text-surface-600 dark:hover:text-surface-300">
            {t('auth.backToHome')}
          </Button>
        </p>
      )}
    </form>
  )

  if (modal) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm motion-safe:animate-fade-in" onClick={onBack}>
        {form}
      </div>
    )
  }

  return (
    <div className="h-screen flex items-center justify-center bg-surface-50 dark:bg-surface-950">
      {form}
    </div>
  )
}
