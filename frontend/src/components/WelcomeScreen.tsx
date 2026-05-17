import { useTranslation } from 'react-i18next'
import { useAppStore } from '@/store'
import BrandWordmark from '@/components/BrandWordmark'
import { createDemoFile } from '@/utils/demo-data'
import { Search, Database, FileSpreadsheet, Globe, Sparkles, HelpCircle, type LucideIcon } from 'lucide-react'
import { cn } from '@/lib/utils'

const EXAMPLES: { key: string; icon: LucideIcon; attachFile?: boolean }[] = [
  { key: 'search', icon: Search },
  { key: 'download', icon: Database },
  { key: 'process', icon: FileSpreadsheet, attachFile: true },
  { key: 'web', icon: Globe },
  { key: 'general', icon: Sparkles },
  { key: 'explain', icon: HelpCircle },
]

export default function WelcomeScreen() {
  const { t } = useTranslation()
  const setExampleQuery = useAppStore((s) => s.setExampleQuery)
  const setPendingFiles = useAppStore((s) => s.setPendingFiles)

  const handleClick = (key: string, attachFile?: boolean) => {
    if (attachFile) {
      setPendingFiles([createDemoFile()])
    }
    setExampleQuery(t(`welcome.examples.${key}.query`))
  }

  return (
    <div className="min-h-full flex flex-col items-center justify-center px-6 py-12">
      <div className="flex flex-col items-center mb-12 motion-safe:animate-fade-in">
        <BrandWordmark size="hero" />
        <p className="mt-4 text-base subtitle-gradient font-medium max-w-lg text-center leading-relaxed">
          {t('welcome.subtitle')}
        </p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 max-w-4xl w-full">
        {EXAMPLES.map(({ key, icon: Icon, attachFile }, i) => (
          <button
            key={key}
            className={cn(
              'flex items-start gap-3 p-4 rounded-2xl border border-surface-150 dark:border-surface-800 bg-white dark:bg-surface-900',
              'hover:border-teal-300 dark:hover:border-teal-700 hover:shadow-md transition-all text-left group card-hover',
              'motion-safe:animate-slide-up',
            )}
            style={{ animationDelay: `${i * 50}ms` }}
            onClick={() => handleClick(key, attachFile)}
          >
            <Icon size={18} className="mt-0.5 text-surface-400 group-hover:text-teal-500 transition-colors shrink-0" />
            <div>
              <p className="text-sm font-medium text-surface-700 dark:text-surface-300 group-hover:text-surface-900 dark:group-hover:text-surface-100 transition-colors">
                {t(`welcome.examples.${key}.label`)}
              </p>
              <p className="text-xs text-surface-500 mt-0.5 leading-relaxed">
                {t(`welcome.examples.${key}.desc`)}
              </p>
            </div>
          </button>
        ))}
      </div>

      <p className="mt-8 text-xs text-surface-400 dark:text-surface-500">
        {t('welcome.formats')}
      </p>
    </div>
  )
}
