import { useMemo, useState } from 'react'
import hljs from 'highlight.js/lib/core'
import r from 'highlight.js/lib/languages/r'
import python from 'highlight.js/lib/languages/python'
import bash from 'highlight.js/lib/languages/bash'
import json from 'highlight.js/lib/languages/json'
import sql from 'highlight.js/lib/languages/sql'
import javascript from 'highlight.js/lib/languages/javascript'
import { Copy, Check } from 'lucide-react'

hljs.registerLanguage('r', r)
hljs.registerLanguage('python', python)
hljs.registerLanguage('bash', bash)
hljs.registerLanguage('json', json)
hljs.registerLanguage('sql', sql)
hljs.registerLanguage('javascript', javascript)

const SAFE_LANGUAGES = new Set(['r', 'python', 'bash', 'json', 'sql', 'javascript', 'plaintext'])

interface CodeBlockProps {
  code: string
  language?: string
}

export default function CodeBlock({ code, language = 'python' }: CodeBlockProps) {
  const [copied, setCopied] = useState(false)

  const safeLang = SAFE_LANGUAGES.has(language) ? language : 'plaintext'

  const highlighted = useMemo(() => {
    try {
      const lang = hljs.getLanguage(safeLang) ? safeLang : 'plaintext'
      return hljs.highlight(code, { language: lang }).value
    } catch {
      return code.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    }
  }, [code, safeLang])

  const handleCopy = async () => {
    await navigator.clipboard.writeText(code)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <div className="relative group">
      <button
        onClick={handleCopy}
        aria-label="Copy code"
        className="absolute top-2 right-2 p-1.5 rounded-md bg-white/80 dark:bg-surface-800/80 border border-surface-200/60 dark:border-surface-700/60 text-surface-400 hover:text-surface-600 dark:hover:text-surface-300 opacity-0 group-hover:opacity-100 transition-all z-10 backdrop-blur-sm"
      >
        {copied ? <Check size={12} className="text-brand-500" /> : <Copy size={12} />}
      </button>
      <pre className="overflow-x-auto bg-surface-50/80 dark:bg-surface-900/40 text-surface-700 dark:text-surface-300 px-4 py-3 text-[12.5px] leading-[1.7] font-mono m-0">
        <code
          className={`hljs language-${safeLang}`}
          dangerouslySetInnerHTML={{ __html: highlighted }}
        />
      </pre>
    </div>
  )
}
