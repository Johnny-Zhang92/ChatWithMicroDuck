import { useId } from 'react'
import type { ReactNode, SVGProps } from 'react'

export type IconName =
  | 'overview'
  | 'conversations'
  | 'device'
  | 'provider'
  | 'analytics'
  | 'settings'
  | 'mic'
  | 'wave'
  | 'wifi'
  | 'bolt'
  | 'heart'
  | 'clock'
  | 'alert'
  | 'chevron'
  | 'user'
  | 'bot'
  | 'info'
  | 'audio'
  | 'link'
  | 'play'
  | 'stop'
  | 'motion'

const paths: Record<IconName, ReactNode> = {
  overview: (
    <>
      <rect x="3" y="3" width="7.5" height="7.5" rx="2" />
      <rect x="13.5" y="3" width="7.5" height="7.5" rx="2" />
      <rect x="3" y="13.5" width="7.5" height="7.5" rx="2" />
      <rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2" />
    </>
  ),
  conversations: (
    <>
      <path d="M20.5 11.5a8.4 8.4 0 0 1-8.5 8.4 8.8 8.8 0 0 1-3.6-.8L4 20.5l1.5-4.4a8.4 8.4 0 1 1 15-4.6Z" />
      <path d="M8.5 10.5h7M8.5 14h4.5" />
    </>
  ),
  device: (
    <>
      <rect x="7" y="7" width="10" height="10" rx="2.5" />
      <path d="M9.5 2.8v2.7M14.5 2.8v2.7M9.5 18.5v2.7M14.5 18.5v2.7M2.8 9.5h2.7M2.8 14.5h2.7M18.5 9.5h2.7M18.5 14.5h2.7" />
      <path d="M10 12h4" />
    </>
  ),
  provider: (
    <>
      <path d="m12 2.8 1.7 5 5 1.7-5 1.7-1.7 5-1.7-5-5-1.7 5-1.7 1.7-5Z" />
      <path d="m19 15.5.9 2.6 2.6.9-2.6.9-.9 2.6-.9-2.6-2.6-.9 2.6-.9.9-2.6Z" />
      <path d="m5 15 .7 1.9 1.9.7-1.9.7L5 20.2l-.7-1.9-1.9-.7 1.9-.7L5 15Z" />
    </>
  ),
  analytics: (
    <>
      <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />
      <path d="M4 14.5 10 9l6 4 5-6" />
    </>
  ),
  settings: (
    <>
      <path d="M4 7h9M17 7h3M4 17h3M11 17h9" />
      <circle cx="15" cy="7" r="2.3" />
      <circle cx="9" cy="17" r="2.3" />
    </>
  ),
  mic: (
    <>
      <rect x="9" y="2.5" width="6" height="11.5" rx="3" />
      <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3.2M8.7 21.2h6.6" />
    </>
  ),
  wave: <path d="M2.5 12h2.2l1.8-6.5L9 18.5l2.3-13L13.6 15l1.7-7.3L17 12h4.5" />,
  wifi: (
    <>
      <path d="M3.5 9.5a12.5 12.5 0 0 1 17 0M6.5 13a8 8 0 0 1 11 0M9.5 16.5a3.6 3.6 0 0 1 5 0" />
      <circle cx="12" cy="20" r=".8" fill="currentColor" stroke="none" />
    </>
  ),
  bolt: <path d="M13.5 2.5 5 13.6h5.5L10 21.5 19 10.2h-5.6l.1-7.7Z" />,
  heart: (
    <path d="M20.4 5.7a5.2 5.2 0 0 0-7.4 0L12 6.7l-1-1a5.2 5.2 0 0 0-7.4 7.4L12 21l8.4-7.9a5.2 5.2 0 0 0 0-7.4Z" />
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5.3l3.4 2" />
    </>
  ),
  alert: (
    <>
      <path d="M12 3.2 2.6 20h18.8L12 3.2Z" />
      <path d="M12 9v4.8M12 17.1v.1" />
    </>
  ),
  chevron: <path d="m6 9 6 6 6-6" />,
  user: (
    <>
      <circle cx="12" cy="8" r="4" />
      <path d="M4.5 21a7.5 7.5 0 0 1 15 0" />
    </>
  ),
  bot: (
    <>
      <rect x="4" y="7.5" width="16" height="12" rx="4" />
      <path d="M12 3.2v4.3M9 13.2v1.4M15 13.2v1.4M8.2 18h7.6" />
      <circle cx="12" cy="2.9" r="1" fill="currentColor" stroke="none" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 10.8v5.5M12 7.5v.1" />
    </>
  ),
  audio: (
    <>
      <path d="M4 9.5h3.5L12 5.5v13L7.5 14.5H4a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1Z" />
      <path d="M15.5 9a4.3 4.3 0 0 1 0 6M18.4 6.2a8.2 8.2 0 0 1 0 11.6" />
    </>
  ),
  link: (
    <>
      <path d="M10 13.7a4.2 4.2 0 0 0 6 0l3-3a4.2 4.2 0 0 0-6-6l-1.2 1.2" />
      <path d="M14 10.3a4.2 4.2 0 0 0-6 0l-3 3a4.2 4.2 0 0 0 6 6l1.2-1.2" />
    </>
  ),
  play: <path d="m8 5 11 7-11 7V5Z" />,
  stop: <rect x="5.5" y="5.5" width="13" height="13" rx="2.2" />,
  motion: (
    <>
      <path d="M3 8h4l2-4 3 16 2-8h7" />
      <path d="M18 4.5v3M21 6h-3" />
    </>
  ),
}

export function Icon({
  name,
  size = 18,
  strokeWidth = 1.7,
  ...rest
}: { name: IconName; size?: number; strokeWidth?: number } & Omit<SVGProps<SVGSVGElement>, 'name'>) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...rest}
    >
      {paths[name]}
    </svg>
  )
}

/** Compact neon wordmark: circular gradient frame with a minimal duck profile. */
export function BrandMark({ className }: { className?: string }) {
  const rawId = useId()
  const id = `md-brand-${rawId.replace(/[^a-zA-Z0-9_-]/g, '')}`
  return (
    <svg className={className} width="48" height="48" viewBox="0 0 48 48" role="img" aria-label="Microduck logo">
      <defs>
        <linearGradient id={`${id}-stroke`} x1="7" y1="5" x2="42" y2="44" gradientUnits="userSpaceOnUse">
          <stop stopColor="#22d3ee" />
          <stop offset="0.52" stopColor="#6366f1" />
          <stop offset="1" stopColor="#c084fc" />
        </linearGradient>
        <linearGradient id={`${id}-fill`} x1="8" y1="6" x2="40" y2="42" gradientUnits="userSpaceOnUse">
          <stop stopColor="#0b1a36" />
          <stop offset="1" stopColor="#111433" />
        </linearGradient>
        <radialGradient id={`${id}-glow`} cx="0.72" cy="0.25" r="0.8">
          <stop stopColor="#a5f3fc" stopOpacity="0.36" />
          <stop offset="1" stopColor="#4f46e5" stopOpacity="0" />
        </radialGradient>
      </defs>
      <rect x="2" y="2" width="44" height="44" rx="15" fill={`url(#${id}-fill)`} stroke={`url(#${id}-stroke)`} strokeWidth="1.5" />
      <rect x="2" y="2" width="44" height="44" rx="15" fill={`url(#${id}-glow)`} />
      <path
        d="M12.5 31.2c1.5-8.4 7.1-15.7 15.2-15.7 4.3 0 7.5 2.1 9 5.4l4.9 1.3-3.6 4.3c-.3 5.2-4.5 8.6-10.6 8.6-4.4 0-8-1.2-10.5-3.3"
        fill="none"
        stroke={`url(#${id}-stroke)`}
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="29.2" cy="22.4" r="1.55" fill="#e0f7ff" />
      <path d="M12.2 32.2h22.2" stroke={`url(#${id}-stroke)`} strokeWidth="1" strokeLinecap="round" opacity="0.45" />
    </svg>
  )
}
