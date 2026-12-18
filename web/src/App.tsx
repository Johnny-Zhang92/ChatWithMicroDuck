import { useEffect, useState } from 'react'
import { useCompanion } from './hooks/useCompanion'
import { AppHeader, type HeaderPill } from './components/AppHeader'
import { SidebarNavigation, type SectionId } from './components/SidebarNavigation'
import { VoiceInteractionHero } from './components/VoiceInteractionHero'
import { DeviceStatusCard } from './components/DeviceStatusCard'
import { ProviderStatusCard } from './components/ProviderStatusCard'
import { SessionStatusCard } from './components/SessionStatusCard'
import { AnalyticsCards } from './components/AnalyticsCards'
import { ConversationPanel } from './components/ConversationPanel'
import { DebugPanel } from './components/DebugPanel'
import { SettingsCard } from './components/SettingsCard'
import { Icon } from './components/Icons'
import { getVoiceStatus, sessionTopLabel } from './lib/voiceStatus'
import type { WaveMode } from './components/AudioWaveform'

const SECTIONS: SectionId[] = ['overview', 'conversations', 'device', 'provider', 'analytics', 'settings']
const MOTION_KEY = 'microduck.reduce-motion'

function initialSection(): SectionId {
  if (typeof window === 'undefined') return 'overview'
  const hash = window.location.hash.replace(/^#/, '')
  return SECTIONS.includes(hash as SectionId) ? (hash as SectionId) : 'overview'
}

function initialReduceMotion(): boolean {
  if (typeof window === 'undefined') return false
  try {
    const stored = window.localStorage.getItem(MOTION_KEY)
    if (stored === '1') return true
    if (stored === '0') return false
  } catch {
    /* localStorage can be unavailable in private contexts */
  }
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
}

export default function App() {
  const c = useCompanion()
  const [activeSection, setActiveSection] = useState<SectionId>(initialSection)
  const [reduceMotion, setReduceMotion] = useState<boolean>(initialReduceMotion)
  const [lastError, setLastError] = useState<string | null>(null)

  useEffect(() => {
    const onHash = () => {
      const hash = window.location.hash.replace(/^#/, '')
      if (SECTIONS.includes(hash as SectionId)) setActiveSection(hash as SectionId)
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    try {
      window.localStorage.setItem(MOTION_KEY, reduceMotion ? '1' : '0')
    } catch {
      /* ignore storage errors */
    }
    // Only override the CSS default; the OS preference remains effective.
    document.documentElement.style.scrollBehavior = reduceMotion ? 'auto' : ''
  }, [reduceMotion])

  useEffect(() => {
    if (c.error) setLastError(c.error)
  }, [c.error])

  const hasConversation = c.conversation.length > 0
  const status = getVoiceStatus({
    connection: c.connection,
    deviceOnline: Boolean(c.device.online),
    session: c.session,
    captureReady: c.captureReady,
    streamingText: c.streamingText,
    error: c.error,
    hasConversation,
  })
  const canStart = c.connection === 'open' && Boolean(c.device.online) && c.session.state === 'IDLE'
  const blocked = !c.pressing && !canStart
  const waveMode: WaveMode =
    c.session.state === 'RECORDING' && c.captureReady
      ? 'recording'
      : c.session.state === 'PLAYING'
        ? 'playing'
        : 'idle'
  const sessionLabel = sessionTopLabel(c.session, hasConversation)
  const wsState = c.connection === 'open' ? '已连接' : c.connection === 'connecting' ? '连接中' : '已断开'
  const pills: HeaderPill[] = [
    {
      label: 'WebSocket',
      value: wsState,
      tone: c.connection === 'open' ? 'ok' : c.connection === 'connecting' ? 'warn' : 'off',
    },
    { label: 'Microduck', value: c.device.online ? '在线' : '离线', tone: c.device.online ? 'ok' : 'off' },
    {
      label: '会话',
      value: sessionLabel,
      tone: c.session.active ? 'ok' : 'neutral',
    },
  ]
  const visibleNotice = c.notice && c.notice.trim() !== 'ui.hello received' ? c.notice : null

  return (
    <div className="app" data-motion={reduceMotion ? 'reduced' : undefined}>
      <AppHeader pills={pills} />
      <div className="app-body">
        <SidebarNavigation activeSection={activeSection} onNavigate={setActiveSection} />
        <main className="main-content">
          {c.error ? (
            <div className="banner banner-error" role="alert">
              <span className="banner-icon" aria-hidden="true">
                <Icon name="alert" size={18} />
              </span>
              <div>
                <strong>操作错误</strong>
                <span>{c.error}</span>
              </div>
            </div>
          ) : null}
          {visibleNotice ? (
            <div className="banner banner-notice" role="status">
              <span className="banner-icon" aria-hidden="true">
                <Icon name="info" size={18} />
              </span>
              <span>{visibleNotice}</span>
            </div>
          ) : null}

          <section id="overview" className="overview-section" aria-label="语音交互总览">
            <VoiceInteractionHero
              session={c.session}
              captureReady={c.captureReady}
              pressing={c.pressing}
              blocked={blocked}
              status={status}
              selectedProvider={c.selectedProvider}
              waveMode={waveMode}
              deviceOnline={Boolean(c.device.online)}
              onStartPtt={c.startPtt}
              onStopPtt={c.stopPtt}
              onStartSession={c.startSession}
              onStopSession={c.stopSession}
            />
            <div className="side-cards">
              <DeviceStatusCard device={c.device} session={c.session} />
              <ProviderStatusCard
                providers={c.providers}
                defaultProvider={c.defaultProvider}
                selectedProvider={c.selectedProvider}
                session={c.session}
                onSelectProvider={c.selectProvider}
              />
              <SessionStatusCard
                session={c.session}
                status={status}
                device={c.device}
                hasConversation={hasConversation}
              />
            </div>
          </section>

          <AnalyticsCards conversation={c.conversation} device={c.device} />

          <ConversationPanel
            entries={c.conversation}
            partialTranscript={c.partialTranscript}
            streamingText={c.streamingText}
            session={c.session}
            status={status}
          />

          <div className="bottom-grid">
            <SettingsCard
              reduceMotion={reduceMotion}
              onToggleReduceMotion={() => setReduceMotion((value) => !value)}
            />
            <DebugPanel
              session={c.session}
              device={c.device}
              error={c.error}
              lastError={lastError}
            />
          </div>

          <footer className="app-footer">
            <span>Microduck AI Companion · Voice Console</span>
            <span>M1.1 · Protocol v1 · CES 2027 concept</span>
          </footer>
        </main>
      </div>
    </div>
  )
}
