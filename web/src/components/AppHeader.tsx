import { BrandMark } from './Icons'

export interface HeaderPill {
  label: string
  value: string
  tone: 'ok' | 'warn' | 'off' | 'neutral'
}

export function AppHeader({ pills }: { pills: HeaderPill[] }) {
  return (
    <header className="topbar">
      <div className="brand-block">
        <BrandMark className="brand-mark" />
        <div className="brand-copy">
          <div className="brand-kicker">CES 2027 · VOICE CONSOLE</div>
          <div className="brand-title">
            Microduck <span>AI Companion</span>
          </div>
          <p className="brand-subtitle">
            Real-time voice companion for Microduck — microphone to cloud, back through the robot&apos;s own speaker.
          </p>
        </div>
      </div>
      <div className="pills" aria-label="系统连接状态">
        {pills.map((pill) => (
          <span className={`pill pill-${pill.tone}`} key={pill.label}>
            <span className="pill-dot" aria-hidden="true" />
            {pill.label}：{pill.value}
          </span>
        ))}
      </div>
    </header>
  )
}
