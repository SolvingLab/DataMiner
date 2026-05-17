type WordmarkSize = 'sm' | 'md' | 'hero'

const containerBySize: Record<WordmarkSize, string> = {
  sm: 'text-sm font-bold font-display tracking-tight',
  md: 'text-[1.05rem] font-bold font-display tracking-tight',
  hero: 'text-5xl md:text-6xl lg:text-7xl select-none font-display tracking-tight',
}

interface BrandWordmarkProps {
  size?: WordmarkSize
  className?: string
}

export default function BrandWordmark({ size = 'sm', className = '' }: BrandWordmarkProps) {
  return (
    <span className={`${containerBySize[size]} ${className}`.trim()}>
      <span className="font-light text-surface-400 dark:text-surface-500">Data</span>
      <span className="font-extrabold italic bg-gradient-to-r from-emerald-400 via-teal-500 to-cyan-500 bg-clip-text text-transparent">Miner</span>
    </span>
  )
}
