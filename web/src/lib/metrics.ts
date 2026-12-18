import type { ConversationEntry, TurnMetrics, TurnTiming } from '../types/protocol'
import { asNumber } from './format'

export interface ConversationAnalytics {
  assistantTurns: number
  sampleCount: number
  averageTotalMs: number | null
  averageFirstTextMs: number | null
  averageFirstAudioMs: number | null
}

function asTiming(value: unknown): TurnTiming | null {
  if (!value || typeof value !== 'object') return null
  const t = value as Record<string, unknown>
  return {
    capture_ready_ms: asNumber(t.capture_ready_ms),
    capture_stopped_ms: asNumber(t.capture_stopped_ms),
    first_text_ms: asNumber(t.first_text_ms),
    first_audio_ms: asNumber(t.first_audio_ms),
    total_ms: asNumber(t.total_ms),
  }
}

export function entryMetrics(entry: ConversationEntry): TurnMetrics | null {
  const metadata = entry.metadata
  if (!metadata || typeof metadata !== 'object') return null
  const raw = (metadata as Record<string, unknown>).metrics
  if (!raw || typeof raw !== 'object') return null
  const m = raw as Record<string, unknown>
  return {
    stream_id: typeof m.stream_id === 'string' ? m.stream_id : undefined,
    capture_seconds: asNumber(m.capture_seconds) ?? undefined,
    capture_frames: asNumber(m.capture_frames) ?? undefined,
    capture_bytes: asNumber(m.capture_bytes) ?? undefined,
    playback_seconds: asNumber(m.playback_seconds) ?? undefined,
    playback_frames: asNumber(m.playback_frames) ?? undefined,
    playback_bytes: asNumber(m.playback_bytes) ?? undefined,
    timing: asTiming(m.timing) ?? undefined,
  }
}

function average(values: number[]): number | null {
  if (values.length === 0) return null
  return values.reduce((sum, v) => sum + v, 0) / values.length
}

/**
 * Analytics are derived only from real assistant conversation entries emitted
 * by the backend (welcome snapshot or conversation.entry).  No synthetic
 * metrics are generated when the history is empty.
 */
export function collectConversationAnalytics(entries: ConversationEntry[]): ConversationAnalytics {
  const assistants = entries.filter((entry) => entry.role === 'assistant')
  const totals: number[] = []
  const firstText: number[] = []
  const firstAudio: number[] = []
  for (const entry of assistants) {
    const metrics = entryMetrics(entry)
    const timing = metrics?.timing
    if (timing?.total_ms !== null && timing?.total_ms !== undefined) totals.push(timing.total_ms)
    if (timing?.first_text_ms !== null && timing?.first_text_ms !== undefined) firstText.push(timing.first_text_ms)
    if (timing?.first_audio_ms !== null && timing?.first_audio_ms !== undefined) firstAudio.push(timing.first_audio_ms)
  }
  return {
    assistantTurns: assistants.length,
    sampleCount: Math.max(totals.length, firstText.length, firstAudio.length),
    averageTotalMs: average(totals),
    averageFirstTextMs: average(firstText),
    averageFirstAudioMs: average(firstAudio),
  }
}
