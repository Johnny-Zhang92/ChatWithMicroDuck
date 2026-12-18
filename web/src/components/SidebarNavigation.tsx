import { Icon } from './Icons'
import type { IconName } from './Icons'

export type SectionId = 'overview' | 'conversations' | 'device' | 'provider' | 'analytics' | 'settings'

const items: { id: SectionId; label: string; caption: string; icon: IconName }[] = [
  { id: 'overview', label: '总览', caption: 'Overview', icon: 'overview' },
  { id: 'conversations', label: '对话记录', caption: 'Conversations', icon: 'conversations' },
  { id: 'device', label: '设备状态', caption: 'Device', icon: 'device' },
  { id: 'provider', label: 'Provider', caption: 'Models', icon: 'provider' },
  { id: 'analytics', label: '分析洞察', caption: 'Analytics', icon: 'analytics' },
  { id: 'settings', label: '设置', caption: 'Settings', icon: 'settings' },
]

export function SidebarNavigation({
  activeSection,
  onNavigate,
}: {
  activeSection: SectionId
  onNavigate: (section: SectionId) => void
}) {
  return (
    <aside className="sidebar glass-panel" aria-label="控制台分区导航">
      <div className="sidebar-label">Navigation</div>
      <nav className="nav-list">
        {items.map((item) => {
          const active = item.id === activeSection
          return (
            <a
              key={item.id}
              href={`#${item.id}`}
              className={`nav-item ${active ? 'nav-item-active' : ''}`}
              aria-current={active ? 'location' : undefined}
              onClick={() => onNavigate(item.id)}
            >
              <span className="nav-icon">
                <Icon name={item.icon} size={18} />
              </span>
              <span className="nav-labels">
                <span className="nav-label">{item.label}</span>
                <span className="nav-caption">{item.caption}</span>
              </span>
            </a>
          )
        })}
      </nav>
      <div className="sidebar-system">
        <div className="sidebar-label">Runtime</div>
        <div className="system-row">
          <span>Transport</span>
          <strong>WS · v1</strong>
        </div>
        <div className="system-row">
          <span>Audio link</span>
          <strong>24 kHz · Mono</strong>
        </div>
        <div className="system-row">
          <span>Interaction</span>
          <strong>PTT · Half-duplex</strong>
        </div>
        <div className="sidebar-signature">Microduck AI Companion · M1.1</div>
      </div>
    </aside>
  )
}
