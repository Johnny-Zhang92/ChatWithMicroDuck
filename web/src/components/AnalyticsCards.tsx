import type { ConversationEntry, DeviceSnapshot } from '../types/protocol'
import { collectConversationAnalytics } from '../lib/metrics'
import { formatHeartbeat, formatMs } from '../lib/format'
import { Icon } from './Icons'
import type { IconName } from './Icons'

function MetricCard({
  icon,
  label,
  value,
  sub,
  unit,
}: {
  icon: IconName
  label: string
  value: string
  sub: string
  unit?: string
}) {
  return (
    <div className="glass-card metric-card">
      <div className="metric-top">
        <span className="metric-icon" aria-hidden="true">
          <Icon name={icon} size={17} />
        </span>
        <span className="metric-label">{label}</span>
      </div>
      <div className="metric-value">
        {value}
        {unit && value !== '—' ? <span className="metric-unit">{unit}</span> : null}
      </div>
      <div className="metric-sub">{sub}</div>
    </div>
  )
}

export function AnalyticsCards({
  conversation,
  device,
}: {
  conversation: ConversationEntry[]
  device: DeviceSnapshot
}) {
  const analytics = collectConversationAnalytics(conversation)
  const sampleNote =
    analytics.sampleCount > 0 ? `基于 ${analytics.sampleCount} 轮真实遥测` : '暂无完成轮次'
  return (
    <section id="analytics" className="analytics-section" aria-labelledby="analytics-heading">
      <div className="section-head">
        <div>
          <div className="eyebrow">OBSERVABILITY</div>
          <h2 id="analytics-heading">分析洞察</h2>
        </div>
        <p className="section-sub">仅使用当前对话的真实元数据与设备心跳；无样本时显示 “—”。</p>
      </div>
      <div className="analytics-grid">
        <MetricCard
          icon="conversations"
          label="总对话轮次"
          value={analytics.assistantTurns > 0 ? String(analytics.assistantTurns) : '—'}
          unit="轮"
          sub={analytics.assistantTurns > 0 ? '当前对话已完成轮次' : '暂无完成轮次'}
        />
        <MetricCard
          icon="clock"
          label="平均响应时间"
          value={formatMs(analytics.averageTotalMs)}
          sub={sampleNote}
        />
        <MetricCard
          icon="bolt"
          label="首文本响应"
          value={formatMs(analytics.averageFirstTextMs)}
          sub={sampleNote}
        />
        <MetricCard
          icon="audio"
          label="首音频响应"
          value={formatMs(analytics.averageFirstAudioMs)}
          sub={sampleNote}
        />
        <MetricCard
          icon="wifi"
          label="设备通信延迟"
          value="—"
          sub={
            device.online
              ? `接口未暴露设备 RTT · 最近心跳 ${formatHeartbeat(device.last_seen_ago_ms)}`
              : '后端接口未提供设备 RTT'
          }
        />
      </div>
    </section>
  )
}
