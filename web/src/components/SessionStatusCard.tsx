import type { DeviceSnapshot, SessionSnapshot } from '../types/protocol'
import type { VoiceStatus } from '../lib/voiceStatus'
import { formatHeartbeat, providerName } from '../lib/format'

export function SessionStatusCard({
  session,
  status,
  device,
  hasConversation,
}: {
  session: SessionSnapshot
  status: VoiceStatus
  device: DeviceSnapshot
  hasConversation: boolean
}) {
  const lifecycle = session.active ? '进行中' : hasConversation ? '已结束' : '未开始'
  return (
    <article className="glass-card status-card session-card" aria-labelledby="session-heading">
      <div className="card-head">
        <div>
          <div className="eyebrow">LIVE SESSION</div>
          <h2 id="session-heading">会话状态</h2>
        </div>
        <span className={`status-chip ${session.active ? 'status-chip-ok' : 'status-chip-idle'}`}>
          <span className="chip-dot" aria-hidden="true" />
          {lifecycle}
        </span>
      </div>

      <dl className="metric-list">
        <div>
          <dt>当前 Provider</dt>
          <dd>
            {session.provider ? providerName(session.provider) : '—'}
            {session.simulated ? <span className="tag tag-mock">模拟</span> : null}
          </dd>
        </div>
        <div>
          <dt>已完成轮次</dt>
          <dd>{session.turns_completed ?? 0}</dd>
        </div>
        <div>
          <dt>当前交互状态</dt>
          <dd>{status.short}</dd>
        </div>
        <div>
          <dt>设备心跳</dt>
          <dd>{device.online ? formatHeartbeat(device.last_seen_ago_ms) : '—'}</dd>
        </div>
      </dl>
    </article>
  )
}
