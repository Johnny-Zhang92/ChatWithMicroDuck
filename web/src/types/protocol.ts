export interface Envelope<T = unknown> {
  version: number
  type: string
  message_id: string
  timestamp: number
  payload: T
}

export interface ProviderStatus {
  name: string
  available: boolean
  simulated?: boolean
  reason?: string | null
  details?: Record<string, unknown>
}

/** Real turn metrics carried in assistant conversation entry metadata. */
export interface TurnTiming {
  capture_ready_ms?: number | null
  capture_stopped_ms?: number | null
  first_text_ms?: number | null
  first_audio_ms?: number | null
  total_ms?: number | null
}

export interface TurnMetrics {
  stream_id?: string
  capture_seconds?: number
  capture_frames?: number
  capture_bytes?: number
  playback_seconds?: number
  playback_frames?: number
  playback_bytes?: number
  timing?: TurnTiming
}

export interface DeviceSnapshot {
  online: boolean
  device_id?: string | null
  name?: string | null
  info?: Record<string, unknown> | null
  connected_at?: string | null
  last_seen_ago_ms?: number | null
  status?: {
    state?: string
    active_stream?: string | null
    active_kind?: string | null
    metrics?: Record<string, unknown>
    duck_echo?: Record<string, unknown> | null
  } | null
}

export interface ConversationEntry {
  id: string
  role: 'user' | 'assistant' | 'system' | string
  text: string
  timestamp: string
  provider?: string | null
  simulated?: boolean
  metadata?: Record<string, unknown>
}

export interface SessionSnapshot {
  active?: boolean
  session_id?: string | null
  state: 'IDLE' | 'PREPARING' | 'RECORDING' | 'PROCESSING' | 'PLAYING' | string
  provider?: string | null
  simulated?: boolean | null
  stream_id?: string | null
  error?: string | null
  created_at?: string | null
  conversation?: ConversationEntry[]
  last_turn?: Record<string, unknown> | null
  turns_completed?: number
}

export interface UiWelcome {
  server_time: string
  protocol_version: number
  heartbeat_interval_ms: number
  device: DeviceSnapshot
  session: SessionSnapshot
  providers: ProviderStatus[]
  default_provider?: string
}

export interface SessionStatePayload {
  active: boolean
  session_id?: string | null
  state: SessionSnapshot['state']
  provider?: string | null
  simulated?: boolean | null
  stream_id?: string | null
  error?: string | null
  turns_completed?: number
  last_turn?: Record<string, unknown> | null
  reason?: string
}
