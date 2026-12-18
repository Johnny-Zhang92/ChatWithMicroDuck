import { useEffect, useRef } from 'react'
import type React from 'react'
import { useCompanion } from './hooks/useCompanion'
import type { ConversationEntry, ProviderStatus, SessionSnapshot } from './types/protocol'

function formatTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleTimeString('zh-CN', { hour12: false })
}

function providerName(name?: string | null): string {
  if (name === 'mock') return 'MockProvider'
  if (name === 'qwen') return 'QwenRealtime'
  return name || '（未选择）'
}

function statusLabel(
  connection: string,
  deviceOnline: boolean,
  session: SessionSnapshot,
  captureReady: boolean,
): { text: string; tone: string } {
  if (connection !== 'open') return { text: '正在连接服务器…', tone: 'pending' }
  if (!deviceOnline) return { text: '设备离线 — 等待 Microduck Audio Bridge 连接', tone: 'offline' }
  switch (session.state) {
    case 'PREPARING':
      return { text: '麦克风准备中（正在丢弃启动瞬态 300 ms）…', tone: 'pending' }
    case 'RECORDING':
      return captureReady
        ? { text: '请开始说话（正在录音）', tone: 'recording' }
        : { text: '正在录音…', tone: 'recording' }
    case 'PROCESSING':
      return { text: '正在处理 / 生成回答…', tone: 'pending' }
    case 'PLAYING':
      return { text: 'Microduck 正在说话…', tone: 'playing' }
    default:
      return { text: '设备在线 — 按住按钮（或空格键）开始说话', tone: 'idle' }
  }
}

function ProviderRow({ p, isDefault }: { p: ProviderStatus; isDefault?: boolean }) {
  return (
    <div className="provider-row">
      <span className={`dot ${p.available ? 'dot-ok' : 'dot-blocked'}`} />
      <div>
        <div className="provider-name">
          {providerName(p.name)}
          {p.simulated ? <span className="tag tag-mock">模拟</span> : null}
          {isDefault ? <span className="tag tag-provider">默认</span> : null}
          <span className={`tag ${p.available ? 'tag-ok' : 'tag-blocked'}`}>
            {p.available ? '可用' : '离线 / BLOCKED'}
          </span>
        </div>
        {!p.available && p.reason ? <div className="provider-reason">{p.reason}</div> : null}
      </div>
    </div>
  )
}

function Entry({ entry }: { entry: ConversationEntry }) {
  const roleLabel =
    entry.role === 'user' ? '你' : entry.role === 'assistant' ? 'Microduck AI' : '系统'
  return (
    <div className={`entry entry-${entry.role}`}>
      <div className="entry-meta">
        <span className="entry-role">{roleLabel}</span>
        {entry.simulated ? <span className="tag tag-mock">模拟</span> : null}
        {entry.provider ? <span className="tag tag-provider">{entry.provider}</span> : null}
        <span className="entry-time">{formatTime(entry.timestamp)}</span>
      </div>
      <div className="entry-text">{entry.text}</div>
    </div>
  )
}

export default function App() {
  const c = useCompanion()
  const status = statusLabel(c.connection, c.device.online, c.session, c.captureReady)
  const conversationEndRef = useRef<HTMLDivElement>(null)
  const canStart = c.connection === 'open' && c.device.online && c.session.state === 'IDLE'
  const blocked = !c.pressing && !canStart
  const providerLabel = c.session.provider ? providerName(c.session.provider) : '（会话开始后显示）'
  const defaultProviderStatus = c.providers.find((p) => p.name === c.defaultProvider)
  const pickerValue = c.session.active && c.session.provider ? c.session.provider : (c.selectedProvider ?? '')
  const selectedProviderLabel = providerName(c.selectedProvider)
  const lastTurn = c.session.last_turn as Record<string, any> | null | undefined
  const timing = (lastTurn?.timing ?? {}) as Record<string, number | null>

  useEffect(() => {
    conversationEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [c.conversation.length, c.streamingText])

  const onPointerDown = (e: React.PointerEvent<HTMLButtonElement>) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return
    e.preventDefault()
    try {
      e.currentTarget.setPointerCapture(e.pointerId)
    } catch {
      /* ignore */
    }
    c.startPtt()
  }
  const onPointerUp = (e: React.PointerEvent<HTMLButtonElement>) => {
    e.preventDefault()
    c.stopPtt()
  }
  const onPointerCancel = (e: React.PointerEvent<HTMLButtonElement>) => {
    e.preventDefault()
    c.stopPtt()
  }
  const onKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>) => {
    if (e.key !== ' ' && e.key !== 'Enter') return
    if (e.repeat) return
    e.preventDefault()
    c.startPtt()
  }
  const onKeyUp = (e: React.KeyboardEvent<HTMLButtonElement>) => {
    if (e.key !== ' ' && e.key !== 'Enter') return
    e.preventDefault()
    c.stopPtt()
  }

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>Microduck AI Companion</h1>
          <p className="subtitle">
            M1-Core / M1.1 · Push-to-Talk 半双工 · Microduck 真实麦克风 / 扬声器 · 笔记本负责会话与模型
          </p>
        </div>
        <div className="pills">
          <span className={`pill ${c.connection === 'open' ? 'pill-ok' : 'pill-warn'}`}>
            WebSocket：{c.connection === 'open' ? '已连接' : c.connection === 'connecting' ? '连接中' : '已断开'}
          </span>
          <span className={`pill ${c.device.online ? 'pill-ok' : 'pill-off'}`}>
            Microduck：{c.device.online ? '在线' : '离线'}
          </span>
          <span className={`pill ${c.session.active ? 'pill-neutral' : 'pill-neutral'}`}>
            会话：{c.session.active ? c.session.state : '未开始'}
          </span>
        </div>
      </header>

      {c.error ? <div className="banner banner-error">错误：{c.error}</div> : null}
      {c.notice ? <div className="banner banner-notice">{c.notice}</div> : null}

      <main className="layout">
        <section className="column">
          <div className="card">
            <h2>设备状态</h2>
            <dl className="status-grid">
              <dt>Microduck</dt>
              <dd>
                {c.device.online ? (
                  <>
                    <span className="name">{c.device.name || c.device.device_id}</span>
                    <span className="mono"> {c.device.device_id}</span>
                  </>
                ) : (
                  '离线'
                )}
              </dd>
              <dt>WebSocket</dt>
              <dd>{c.connection === 'open' ? '已连接 /ws/ui' : c.connection}</dd>
              <dt>当前音频状态</dt>
              <dd>{c.device.status?.state ?? c.session.state}</dd>
              <dt>当前 Provider</dt>
              <dd>
                {providerLabel}
                {c.session.simulated ? <span className="tag tag-mock">模拟</span> : null}
              </dd>
              <dt>当前会话状态</dt>
              <dd>{c.session.active ? c.session.state : '无会话'}</dd>
              <dt>当前录音流</dt>
              <dd className="mono">{c.session.stream_id ?? '—'}</dd>
            </dl>
            <div className="providers">
              <h3>Provider 状态</h3>
              {c.providers.length === 0 ? <div className="muted">尚未收到 Provider 状态</div> : null}
              {c.providers.map((p) => (
                <ProviderRow key={p.name} p={p} isDefault={p.name === c.defaultProvider} />
              ))}
              <label className="provider-picker">
                <span>新会话 Provider</span>
                <select
                  aria-label="选择会话 Provider"
                  value={pickerValue}
                  onChange={(e) => c.selectProvider(e.target.value)}
                  disabled={Boolean(c.session.active) || c.providers.length === 0}
                >
                  {!pickerValue ? (
                    <option value="" disabled>
                      请选择
                    </option>
                  ) : null}
                  {c.providers.map((p) => (
                    <option key={p.name} value={p.name} disabled={!p.available}>
                      {providerName(p.name)}
                      {p.name === 'mock' ? '（模拟模式）' : p.available ? '' : '（离线）'}
                    </option>
                  ))}
                </select>
              </label>
              {c.session.active ? (
                <div className="muted">会话进行中，结束会话后可切换 Provider。</div>
              ) : null}
              {defaultProviderStatus && !defaultProviderStatus.available ? (
                <div className="provider-warning">
                  {c.selectedProvider && c.selectedProvider !== c.defaultProvider
                    ? `默认 Provider ${providerName(c.defaultProvider)} 离线/不可用，已回退到 ${selectedProviderLabel}${c.selectedProvider === 'mock' ? '（模拟模式，不进行真实语音识别）' : ''}。`
                    : `Provider ${providerName(c.defaultProvider)} 离线/不可用；请选择可用的 MockProvider 进行工程测试。`}
                </div>
              ) : null}
            </div>
          </div>

          <div className="card voice-card">
            <h2>语音交互</h2>
            <div className={`status-line status-${status.tone}`}>{status.text}</div>
            <button
              type="button"
              className={`ptt-button ${c.pressing ? 'pressing' : ''} ${blocked ? 'blocked' : ''}`}
              aria-label="按住说话，松开结束"
              aria-pressed={c.pressing}
              aria-disabled={blocked}
              onPointerDown={onPointerDown}
              onPointerUp={onPointerUp}
              onPointerCancel={onPointerCancel}
              onLostPointerCapture={() => c.stopPtt()}
              onKeyDown={onKeyDown}
              onKeyUp={onKeyUp}
              onBlur={() => c.stopPtt()}
              onContextMenu={(e) => e.preventDefault()}
            >
              <span className="ptt-main">
                {c.session.state === 'PLAYING'
                  ? 'Microduck 正在说话…'
                  : c.session.state === 'PROCESSING'
                    ? '正在生成回答…'
                    : c.pressing
                      ? c.captureReady
                        ? '请开始说话…'
                        : '麦克风准备中…'
                      : '按住说话'}
              </span>
              <span className="ptt-sub">
                {c.pressing ? '松开结束' : '鼠标 / 触摸按住 · 键盘按住空格或回车'}
              </span>
            </button>
            <div className="session-actions">
              <button type="button" onClick={c.startSession} disabled={!c.device.online || c.session.active}>
                开始会话
              </button>
              <button type="button" onClick={c.stopSession} disabled={!c.session.active}>
                结束会话
              </button>
            </div>
            <p className="hint">
              {c.captureReady
                ? '设备已完成 300 ms 启动瞬态丢弃并开始采集；现在说话会被发送到笔记本。'
                : '按下后先等待“请开始说话”，再对着 Microduck 的麦克风说话。'}
            </p>
          </div>
        </section>

        <section className="column">
          <div className="card conversation-card">
            <h2>对话</h2>
            <div className="conversation">
              {c.conversation.length === 0 && !c.streamingText && !c.partialTranscript ? (
                <div className="empty">
                  还没有对话。按住左侧按钮，对着 Microduck 说话即可开始。
                </div>
              ) : null}
              {c.conversation.map((entry) => (
                <Entry key={entry.id} entry={entry} />
              ))}
              {c.partialTranscript ? (
                <div className="entry entry-user live">
                  <div className="entry-meta">
                    <span className="entry-role">你（正在识别）</span>
                  </div>
                  <div className="entry-text">{c.partialTranscript}</div>
                </div>
              ) : null}
              {c.streamingText ? (
                <div className="entry entry-assistant live">
                  <div className="entry-meta">
                    <span className="entry-role">Microduck AI（正在生成）</span>
                    {c.session.simulated ? <span className="tag tag-mock">模拟</span> : null}
                  </div>
                  <div className="entry-text">{c.streamingText}</div>
                </div>
              ) : null}
              <div ref={conversationEndRef} />
            </div>
          </div>

          <div className="card">
            <h2>调试信息</h2>
            <dl className="status-grid">
              <dt>Session</dt>
              <dd className="mono">{c.session.session_id ?? '—'}</dd>
              <dt>最近一轮采集</dt>
              <dd>
                {lastTurn
                  ? `${lastTurn.capture_seconds ?? '?'} s / ${lastTurn.capture_frames ?? '?'} 帧 / ${lastTurn.capture_bytes ?? '?'} 字节`
                  : '—'}
              </dd>
              <dt>最近一轮播放</dt>
              <dd>
                {lastTurn
                  ? `${lastTurn.playback_seconds ?? '?'} s / ${lastTurn.playback_frames ?? '?'} 帧 / ${lastTurn.playback_bytes ?? '?'} 字节`
                  : '—'}
              </dd>
              <dt>首文本 / 首音频</dt>
              <dd>
                {lastTurn
                  ? `${timing.first_text_ms ?? '—'} ms / ${timing.first_audio_ms ?? '—'} ms`
                  : '—'}
              </dd>
              <dt>已完成轮次</dt>
              <dd>{c.session.turns_completed ?? 0}</dd>
              <dt>设备心跳</dt>
              <dd>
                {c.device.online && c.device.last_seen_ago_ms != null
                  ? `${c.device.last_seen_ago_ms} ms 前`
                  : '—'}
              </dd>
            </dl>
            <p className="hint">
              仅用于 M1 调试；MockProvider 不会进行语音识别，所有模拟文本/音频均带“模拟”标记。
              QwenRealtime 在缺少 API Key / Workspace / 模型或地域不支持时显示离线 / BLOCKED；
              可在结束会话后切换 Provider，Mock 始终为模拟模式。
            </p>
          </div>
        </section>
      </main>
    </div>
  )
}
