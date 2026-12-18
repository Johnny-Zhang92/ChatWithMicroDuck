import type { DeviceSnapshot, SessionSnapshot } from '../types/protocol'
import { asNumber, formatHeartbeat, formatMs } from '../lib/format'
import { Icon } from './Icons'

function describeStream(
  lastTurn: Record<string, unknown> | null | undefined,
  secondsKey: 'capture_seconds' | 'playback_seconds',
  framesKey: 'capture_frames' | 'playback_frames',
  bytesKey: 'capture_bytes' | 'playback_bytes',
): string {
  if (!lastTurn) return '—'
  const seconds = asNumber(lastTurn[secondsKey])
  const frames = asNumber(lastTurn[framesKey])
  const bytes = asNumber(lastTurn[bytesKey])
  if (seconds === null && frames === null && bytes === null) return '—'
  return `${seconds ?? '—'} s / ${frames ?? '—'} 帧 / ${bytes ?? '—'} 字节`
}

export function DebugPanel({
  session,
  device,
  error,
  lastError,
}: {
  session: SessionSnapshot
  device: DeviceSnapshot
  error: string | null
  lastError: string | null
}) {
  const lastTurn = session.last_turn
  const timing = (lastTurn?.timing ?? {}) as Record<string, unknown>
  const recency = error ?? lastError
  return (
    <details className="glass-card debug-panel">
      <summary className="debug-summary">
        <span className="debug-summary-title">
          <span className="debug-summary-icon" aria-hidden="true">
            <Icon name="info" size={17} />
          </span>
          <span>
            <span className="eyebrow">ENGINEERING</span>
            <span className="debug-title">调试信息</span>
          </span>
        </span>
        <span className="debug-summary-meta">
          <span>Session telemetry</span>
          <Icon name="chevron" size={16} className="debug-chevron" />
        </span>
      </summary>
      <div className="debug-body">
        <dl className="debug-grid">
          <div>
            <dt>Session ID</dt>
            <dd className="mono">{session.session_id ?? '—'}</dd>
          </div>
          <div>
            <dt>最近一轮采集</dt>
            <dd>{describeStream(lastTurn, 'capture_seconds', 'capture_frames', 'capture_bytes')}</dd>
          </div>
          <div>
            <dt>最近一轮播放</dt>
            <dd>{describeStream(lastTurn, 'playback_seconds', 'playback_frames', 'playback_bytes')}</dd>
          </div>
          <div>
            <dt>首文本 / 首音频</dt>
            <dd>
              {lastTurn
                ? `${formatMs(asNumber(timing.first_text_ms))} / ${formatMs(asNumber(timing.first_audio_ms))}`
                : '—'}
            </dd>
          </div>
          <div>
            <dt>已完成轮次</dt>
            <dd>{session.turns_completed ?? 0}</dd>
          </div>
          <div>
            <dt>设备心跳</dt>
            <dd>{device.online ? formatHeartbeat(device.last_seen_ago_ms) : '—'}</dd>
          </div>
          <div className="debug-error-row">
            <dt>最近错误</dt>
            <dd className={recency ? 'debug-error-text' : ''}>{recency || '无'}</dd>
          </div>
        </dl>
        <p className="hint debug-hint">
          调试数据直接来自现有会话快照与轮次遥测。MockProvider 的文本与音频始终标记为模拟；QwenRealtime
          的配置完整度与当前会话连接状态在 Provider 卡片中分别显示。
        </p>
      </div>
    </details>
  )
}
