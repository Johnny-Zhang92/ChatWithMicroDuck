import type { SessionSnapshot } from '../types/protocol'

export type VoiceTone =
  | 'idle'
  | 'pending'
  | 'recording'
  | 'processing'
  | 'playing'
  | 'offline'
  | 'error'
  | 'ended'

export interface VoiceStatus {
  tone: VoiceTone
  /** Main status line, preserving the M1 wording used by browser tests. */
  text: string
  /** Compact label for the session / device cards. */
  short: string
}

export interface VoiceStatusInput {
  connection: 'connecting' | 'open' | 'closed'
  deviceOnline: boolean
  session: SessionSnapshot
  captureReady: boolean
  streamingText: string
  error: string | null
  hasConversation: boolean
}

/**
 * Single source of truth for the visible PTT state.  The state machine lives
 * in useCompanion/SessionManager; this only turns its state into copy.
 */
export function getVoiceStatus(input: VoiceStatusInput): VoiceStatus {
  const { connection, deviceOnline, session, captureReady, streamingText, error, hasConversation } = input
  if (connection === 'connecting') {
    return { tone: 'pending', text: '设备连接中 — 正在连接控制台…', short: '连接中' }
  }
  if (connection !== 'open') {
    return { tone: 'offline', text: '控制台连接已断开，正在重连…', short: '已断开' }
  }
  if (!deviceOnline) {
    return { tone: 'offline', text: '设备离线 — 等待 Microduck Audio Bridge 连接', short: '设备离线' }
  }
  switch (session.state) {
    case 'PREPARING':
      return { tone: 'pending', text: '麦克风准备中（正在丢弃启动瞬态 300 ms）…', short: '麦克风准备中' }
    case 'RECORDING':
      return captureReady
        ? { tone: 'recording', text: '请开始说话（正在录音）', short: '请开始说话' }
        : { tone: 'recording', text: '正在录音…', short: '正在录音' }
    case 'PROCESSING':
      return streamingText
        ? { tone: 'processing', text: 'AI 正在生成回答…', short: 'AI 生成中' }
        : { tone: 'processing', text: '正在处理…', short: '正在处理' }
    case 'PLAYING':
      return { tone: 'playing', text: 'Microduck 正在播放回答…', short: 'Microduck 播放中' }
    default:
      if (error) return { tone: 'error', text: '出现错误 — 可查看提示后重试', short: '错误' }
      if (session.active) {
        return { tone: 'idle', text: '设备在线 — 按住按钮（或空格键）开始说话', short: '会话待命' }
      }
      if (hasConversation) {
        return { tone: 'ended', text: '会话已结束 — 按住按钮（或空格键）开始新会话', short: '会话已结束' }
      }
      return { tone: 'idle', text: '设备在线 — 按住按钮（或空格键）开始说话', short: '待命' }
  }
}

export function sessionTopLabel(session: SessionSnapshot, hasConversation: boolean): string {
  if (session.active) return session.state === 'IDLE' ? '空闲' : sessionShortState(session.state)
  return hasConversation ? '已结束' : '未开始'
}

function sessionShortState(state: string): string {
  switch (state) {
    case 'PREPARING':
      return '准备中'
    case 'RECORDING':
      return '录音中'
    case 'PROCESSING':
      return '处理中'
    case 'PLAYING':
      return '播放中'
    default:
      return state
  }
}
