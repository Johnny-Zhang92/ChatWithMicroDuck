import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'
import type { ConversationEntry, SessionSnapshot } from '../types/protocol'
import type { VoiceStatus } from '../lib/voiceStatus'
import { formatTime, providerName } from '../lib/format'
import { Icon } from './Icons'

interface Props {
  entries: ConversationEntry[]
  partialTranscript: string
  streamingText: string
  session: SessionSnapshot
  status: VoiceStatus
}

function roleLabel(role: string): string {
  if (role === 'user') return '你'
  if (role === 'assistant') return 'Microduck AI'
  return '系统'
}

function EntryView({ entry, turn }: { entry: ConversationEntry; turn?: number }) {
  const iconName = entry.role === 'user' ? 'user' : entry.role === 'assistant' ? 'bot' : 'info'
  return (
    <div className={`entry entry-${entry.role}`}>
      <div className="entry-avatar" aria-hidden="true">
        <Icon name={iconName} size={17} />
      </div>
      <div className="entry-content">
        <div className="entry-meta">
          <span className="entry-role">{roleLabel(entry.role)}</span>
          {turn ? <span className="entry-turn">第 {turn} 轮</span> : null}
          {entry.simulated ? <span className="tag tag-mock">模拟</span> : null}
          {entry.provider ? (
            <span className={`tag tag-provider tag-provider-${entry.provider}`}>{providerName(entry.provider)}</span>
          ) : null}
          <span className="entry-time">{formatTime(entry.timestamp)}</span>
        </div>
        <div className="entry-text">{entry.text}</div>
      </div>
    </div>
  )
}

function submittedSubtitle(provider: string | null | undefined): string {
  if (provider === 'qwen') return '服务端未返回逐字转写'
  if (provider === 'mock') return '模拟模式不进行语音识别'
  return '无转写文本'
}

function VoiceSubmitted({
  turn,
  provider,
  live = false,
}: {
  turn?: number
  provider: string | null | undefined
  live?: boolean
}) {
  return (
    <div className={`entry entry-user entry-voice-submitted ${live ? 'live' : ''}`}>
      <div className="voice-note">
        <span className="voice-note-icon" aria-hidden="true">
          <Icon name="mic" size={15} />
        </span>
        <span className="voice-note-copy">
          <span className="voice-note-title">语音输入已提交</span>
          <span className="voice-note-sub">{submittedSubtitle(provider)}</span>
        </span>
        {turn ? <span className="voice-note-turn">第 {turn} 轮</span> : null}
      </div>
    </div>
  )
}

export function ConversationPanel({ entries, partialTranscript, streamingText, session, status }: Props) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const assistantCount = entries.filter((entry) => entry.role === 'assistant').length
  const completedTurns = session.turns_completed ?? assistantCount
  const activeTurn =
    Boolean(session.active) &&
    (session.state === 'PREPARING' ||
      session.state === 'RECORDING' ||
      session.state === 'PROCESSING' ||
      session.state === 'PLAYING')
  const liveTurnNumber = completedTurns + 1
  const audioSubmitted = Boolean(session.active) && (session.state === 'PROCESSING' || session.state === 'PLAYING')
  const currentRound = activeTurn ? liveTurnNumber : completedTurns

  const items: ReactNode[] = []
  let lastWasUser = false
  let assistantOrdinal = 0
  for (const entry of entries) {
    if (entry.role === 'assistant') {
      assistantOrdinal += 1
      if (!lastWasUser) {
        items.push(<VoiceSubmitted key={`voice-${entry.id}`} provider={entry.provider ?? session.provider} turn={assistantOrdinal} />)
      }
      items.push(<EntryView key={entry.id} entry={entry} turn={assistantOrdinal} />)
      lastWasUser = false
    } else if (entry.role === 'user') {
      items.push(<EntryView key={entry.id} entry={entry} turn={assistantOrdinal + 1} />)
      lastWasUser = true
    } else {
      items.push(<EntryView key={entry.id} entry={entry} />)
    }
  }

  useEffect(() => {
    const el = scrollRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [entries, streamingText, partialTranscript, audioSubmitted])

  const empty = entries.length === 0 && !streamingText && !partialTranscript && !audioSubmitted
  const showLiveInputNote = audioSubmitted && !partialTranscript && !lastWasUser

  return (
    <section id="conversations" className="glass-card conversation-card" aria-labelledby="conversations-heading">
      <div className="card-head conversation-head">
        <div>
          <div className="eyebrow">CONVERSATION</div>
          <h2 id="conversations-heading">对话记录</h2>
        </div>
        <div className="conversation-meta">
          <span className="mini-chip">
            <Icon name="wave" size={13} />
            {status.short}
          </span>
          <span className="mini-chip">当前轮次 {activeTurn || completedTurns > 0 ? `第 ${currentRound} 轮` : '—'}</span>
        </div>
      </div>

      <div className="conversation" ref={scrollRef} aria-live="polite">
        {empty ? (
          <div className="empty">
            <span className="empty-icon" aria-hidden="true">
              <Icon name="mic" size={24} />
            </span>
            <strong>还没有对话</strong>
            <span>按住左侧话筒，对 Microduck 说出第一句话。</span>
          </div>
        ) : null}
        {items}
        {partialTranscript ? (
          <div className="entry entry-user live">
            <div className="entry-avatar" aria-hidden="true">
              <Icon name="user" size={17} />
            </div>
            <div className="entry-content">
              <div className="entry-meta">
                <span className="entry-role">你（正在识别）</span>
                <span className="entry-turn">第 {liveTurnNumber} 轮</span>
              </div>
              <div className="entry-text">{partialTranscript}</div>
            </div>
          </div>
        ) : null}
        {showLiveInputNote ? <VoiceSubmitted live provider={session.provider} turn={liveTurnNumber} /> : null}
        {streamingText ? (
          <div className="entry entry-assistant live">
            <div className="entry-avatar" aria-hidden="true">
              <Icon name="bot" size={17} />
            </div>
            <div className="entry-content">
              <div className="entry-meta">
                <span className="entry-role">Microduck AI（正在生成）</span>
                <span className="entry-turn">第 {liveTurnNumber} 轮</span>
                {session.simulated ? <span className="tag tag-mock">模拟</span> : null}
              </div>
              <div className="entry-text">{streamingText}</div>
            </div>
          </div>
        ) : null}
      </div>
    </section>
  )
}
