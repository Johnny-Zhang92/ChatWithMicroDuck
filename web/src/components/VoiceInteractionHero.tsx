import type { KeyboardEvent, PointerEvent } from 'react'
import type { SessionSnapshot } from '../types/protocol'
import type { VoiceStatus } from '../lib/voiceStatus'
import { providerName } from '../lib/format'
import { AudioWaveform, type WaveMode } from './AudioWaveform'
import { Icon } from './Icons'

interface Props {
  session: SessionSnapshot
  captureReady: boolean
  pressing: boolean
  blocked: boolean
  status: VoiceStatus
  selectedProvider: string | null
  waveMode: WaveMode
  deviceOnline: boolean
  onStartPtt: () => void
  onStopPtt: () => void
  onStartSession: () => void
  onStopSession: () => void
}

export function VoiceInteractionHero({
  session,
  captureReady,
  pressing,
  blocked,
  status,
  selectedProvider,
  waveMode,
  deviceOnline,
  onStartPtt,
  onStopPtt,
  onStartSession,
  onStopSession,
}: Props) {
  const onPointerDown = (e: PointerEvent<HTMLButtonElement>) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return
    e.preventDefault()
    // Keep the keyboard contract usable after a mouse press without changing
    // the PTT state machine in useCompanion.
    e.currentTarget.focus({ preventScroll: true })
    try {
      e.currentTarget.setPointerCapture(e.pointerId)
    } catch {
      /* ignore */
    }
    onStartPtt()
  }
  const onPointerUp = (e: PointerEvent<HTMLButtonElement>) => {
    e.preventDefault()
    onStopPtt()
  }
  const onPointerCancel = (e: PointerEvent<HTMLButtonElement>) => {
    e.preventDefault()
    onStopPtt()
  }
  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key !== ' ' && e.key !== 'Enter') return
    if (e.repeat) return
    e.preventDefault()
    onStartPtt()
  }
  const onKeyUp = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key !== ' ' && e.key !== 'Enter') return
    e.preventDefault()
    onStopPtt()
  }

  const pttLabel =
    session.state === 'PLAYING'
      ? 'Microduck 正在播放…'
      : session.state === 'PROCESSING'
        ? '正在生成回答…'
        : pressing
          ? captureReady
            ? '请开始说话…'
            : '麦克风准备中…'
          : '按住说话'
  const pttSub = pressing
    ? '松开结束'
    : session.state === 'PLAYING'
      ? '等待播放完成'
      : session.state === 'PROCESSING'
        ? '等待模型回答'
        : '鼠标 / 触摸按住 · 空格或回车'
  const hint = captureReady
    ? '设备已完成 300 ms 启动瞬态丢弃并开始采集；现在说话会被发送到笔记本。'
    : session.state === 'PROCESSING' || session.state === 'PLAYING'
      ? '本轮进行中，请等待 Microduck 回到空闲后再开始下一轮。'
      : '按下后先等待“请开始说话”，再对着 Microduck 的麦克风说话。'

  return (
    <section className="glass-card hero-card voice-card" aria-labelledby="voice-welcome">
      <div className="hero-top">
        <div className="hero-copy">
          <div className="eyebrow">
            <span className="eyebrow-dot" aria-hidden="true" />
            LIVE VOICE INTERACTION
          </div>
          <h1 id="voice-welcome" className="hero-title">
            <span className="hero-greeting">你好，欢迎使用</span>
            <span className="hero-product">Microduck AI Companion</span>
          </h1>
          <p className="hero-subtitle">
            按住说话，让 Microduck 用真实麦克风聆听，由云端 AI 思考，再从自己的扬声器回应你。
          </p>
        </div>
        <div className="hero-badges" aria-label="当前运行模式">
          <span className="badge">
            <Icon name="provider" size={14} />
            {providerName(selectedProvider)}
          </span>
          <span className="badge">
            <Icon name="wave" size={14} />
            PTT · Half-duplex
          </span>
        </div>
      </div>

      <div className="voice-stage">
        <AudioWaveform mode={waveMode} side="left" />
        <div className={`mic-cluster mic-${status.tone}`}>
          <span className="mic-orbit mic-orbit-one" aria-hidden="true" />
          <span className="mic-orbit mic-orbit-two" aria-hidden="true" />
          <button
            type="button"
            className={`ptt-button ptt-${status.tone} ${pressing ? 'pressing' : ''} ${blocked ? 'blocked' : ''}`}
            aria-label="按住说话，松开结束"
            aria-pressed={pressing}
            aria-disabled={blocked}
            onPointerDown={onPointerDown}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerCancel}
            onLostPointerCapture={onStopPtt}
            onKeyDown={onKeyDown}
            onKeyUp={onKeyUp}
            onBlur={onStopPtt}
            onContextMenu={(e) => e.preventDefault()}
          >
            <span className="ptt-icon" aria-hidden="true">
              <Icon name="mic" size={32} />
            </span>
            <span className="ptt-main">{pttLabel}</span>
            <span className="ptt-sub">{pttSub}</span>
          </button>
        </div>
        <AudioWaveform mode={waveMode} side="right" />
      </div>

      <div className={`status-line status-${status.tone}`} role="status" aria-live="polite">
        <span className="status-dot" aria-hidden="true" />
        <span>{status.text}</span>
      </div>

      <div className="session-actions">
        <button
          type="button"
          className="btn btn-primary"
          onClick={onStartSession}
          disabled={!deviceOnline || session.active}
        >
          <Icon name="play" size={15} />
          开始会话
        </button>
        <button
          type="button"
          className="btn btn-ghost"
          onClick={onStopSession}
          disabled={!session.active}
        >
          <Icon name="stop" size={15} />
          结束会话
        </button>
      </div>

      <p className="hint hero-hint">{hint}</p>
      <p className="waveform-note">声场动画仅随录音 / 播放状态联动，不代表实时音频振幅。</p>
    </section>
  )
}
