import type { DeviceSnapshot, SessionSnapshot } from '../types/protocol'
import { formatHeartbeat, formatState } from '../lib/format'
import { Icon } from './Icons'

export function DeviceStatusCard({ device, session }: { device: DeviceSnapshot; session: SessionSnapshot }) {
  const online = Boolean(device.online)
  const audioState = device.status?.state ?? session.state
  return (
    <article id="device" className="glass-card status-card device-card" aria-labelledby="device-heading">
      <div className="card-head">
        <div>
          <div className="eyebrow">HARDWARE</div>
          <h2 id="device-heading">设备状态</h2>
        </div>
        <span className={`status-chip ${online ? 'status-chip-ok' : 'status-chip-off'}`}>
          <span className="chip-dot" aria-hidden="true" />
          {online ? '在线' : '离线'}
        </span>
      </div>

      <div className="device-visual">
        <div className={`device-orb ${online ? 'device-orb-online' : ''}`} aria-hidden="true">
          <span className="orb-ring orb-ring-one" />
          <span className="orb-ring orb-ring-two" />
          <span className="orb-core">
            <Icon name="device" size={26} />
          </span>
        </div>
        <div className="device-identity">
          <div className="device-name">{device.name || 'Microduck'}</div>
          <div className="device-id mono">{device.device_id || '—'}</div>
        </div>
      </div>

      <dl className="metric-list">
        <div>
          <dt>当前音频状态</dt>
          <dd>{formatState(audioState)}</dd>
        </div>
        <div>
          <dt>当前会话状态</dt>
          <dd>{session.active ? formatState(session.state) : '无活动会话'}</dd>
        </div>
        <div>
          <dt>最近心跳</dt>
          <dd>{online ? formatHeartbeat(device.last_seen_ago_ms) : '—'}</dd>
        </div>
      </dl>
    </article>
  )
}
