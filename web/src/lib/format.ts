/** Pure display helpers for the console (no protocol or backend changes). */

export function formatTime(iso: string | undefined | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleTimeString('zh-CN', { hour12: false })
}

export function formatMs(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  if (Math.abs(value) >= 1000) return `${(value / 1000).toFixed(2)} s`
  return `${Math.round(value)} ms`
}

export function formatHeartbeat(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  if (value < 1000) return `${Math.max(0, Math.round(value))} ms 前`
  return `${(value / 1000).toFixed(1)} s 前`
}

export function providerName(name: string | null | undefined): string {
  if (name === 'mock') return 'MockProvider'
  if (name === 'qwen') return 'QwenRealtime'
  return name || '（未选择）'
}

const STATE_LABELS: Record<string, string> = {
  IDLE: '空闲',
  PREPARING: '准备中',
  RECORDING: '录音中',
  PROCESSING: '处理中',
  PLAYING: '播放中',
  BUSY: '忙碌',
  ERROR: '错误',
}

export function formatState(state: string | null | undefined): string {
  if (!state) return '—'
  return STATE_LABELS[state] ?? state
}

export function asNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

export function asString(value: unknown): string {
  return typeof value === 'string' ? value : ''
}
