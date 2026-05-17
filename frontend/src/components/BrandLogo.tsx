interface BrandLogoProps {
  size?: number
  className?: string
}

export default function BrandLogo({ size = 32, className = '' }: BrandLogoProps) {
  const id = `dm-${size}`
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 32 32"
      width={size}
      height={size}
      className={className}
    >
      <defs>
        <linearGradient id={`${id}-bg`} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#2dd4bf" />
          <stop offset="50%" stopColor="#14b8a6" />
          <stop offset="100%" stopColor="#0d9488" />
        </linearGradient>
        <linearGradient id={`${id}-gem`} x1="50%" y1="0%" x2="50%" y2="100%">
          <stop offset="0%" stopColor="#ffffff" stopOpacity="0.95" />
          <stop offset="100%" stopColor="#ffffff" stopOpacity="0.7" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="30" height="30" rx="9" fill={`url(#${id}-bg)`} />
      {/* Gem / crystal — data refined from raw */}
      <polygon points="16,7 22,14 19,24 13,24 10,14" fill={`url(#${id}-gem)`} opacity="0.92" />
      {/* Facet lines */}
      <line x1="16" y1="7" x2="13" y2="24" stroke="#0d9488" strokeWidth="0.6" opacity="0.35" />
      <line x1="16" y1="7" x2="19" y2="24" stroke="#0d9488" strokeWidth="0.6" opacity="0.35" />
      <line x1="10" y1="14" x2="22" y2="14" stroke="#0d9488" strokeWidth="0.6" opacity="0.3" />
      {/* Data scatter dots — raw data being mined */}
      <circle cx="7" cy="10" r="1" fill="white" opacity="0.4" />
      <circle cx="25" cy="11" r="0.8" fill="white" opacity="0.35" />
      <circle cx="6" cy="19" r="0.7" fill="white" opacity="0.3" />
      <circle cx="26" cy="21" r="0.9" fill="white" opacity="0.35" />
    </svg>
  )
}

export function UserAvatar({ size = 32 }: { size?: number }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 32 32"
      width={size}
      height={size}
    >
      <defs>
        <linearGradient id="dm-user" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#94a3b8" />
          <stop offset="100%" stopColor="#64748b" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="30" height="30" rx="9" fill="url(#dm-user)" />
      <circle cx="16" cy="12.5" r="4.5" fill="white" opacity="0.85" />
      <path d="M8 26 C8 20.5 11.5 17 16 17 C20.5 17 24 20.5 24 26" fill="white" opacity="0.85" />
    </svg>
  )
}
