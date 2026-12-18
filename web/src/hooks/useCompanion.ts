import { useCallback, useEffect, useRef, useState } from 'react'
import type {
  ConversationEntry,
  DeviceSnapshot,
  Envelope,
  ProviderStatus,
  SessionSnapshot,
  SessionStatePayload,
  UiWelcome,
} from '../types/protocol'

export type ConnectionState = 'connecting' | 'open' | 'closed'

function makeEnvelope(type: string, payload: Record<string, unknown> = {}): string {
  const id =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`
  return JSON.stringify({
    version: 1,
    type,
    message_id: id,
    timestamp: Date.now(),
    payload,
  })
}

const EMPTY_SESSION: SessionSnapshot = { active: false, state: 'IDLE' }
const EMPTY_DEVICE: DeviceSnapshot = { online: false }

export function useCompanion() {
  const [connection, setConnection] = useState<ConnectionState>('connecting')
  const [device, setDevice] = useState<DeviceSnapshot>(EMPTY_DEVICE)
  const [session, setSession] = useState<SessionSnapshot>(EMPTY_SESSION)
  const [providers, setProviders] = useState<ProviderStatus[]>([])
  const [defaultProvider, setDefaultProvider] = useState<string | null>(null)
  const [selectedProvider, setSelectedProvider] = useState<string | null>(null)
  const [conversation, setConversation] = useState<ConversationEntry[]>([])
  const [partialTranscript, setPartialTranscript] = useState('')
  const [streamingText, setStreamingText] = useState('')
  const [captureReady, setCaptureReady] = useState(false)
  const [pressing, setPressing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const wsRef = useRef<WebSocket | null>(null)
  const pressingRef = useRef(false)
  const reconnectTimer = useRef<number | null>(null)
  const stopPttRef = useRef<() => void>(() => {})

  const send = useCallback((type: string, payload: Record<string, unknown> = {}): boolean => {
    const ws = wsRef.current
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      setError('WebSocket 未连接，请稍候重试')
      return false
    }
    ws.send(makeEnvelope(type, payload))
    return true
  }, [])

  useEffect(() => {
    let disposed = false

    const handleMessage = (raw: string) => {
      let env: Envelope
      try {
        env = JSON.parse(raw) as Envelope
      } catch {
        return
      }
      const p = (env.payload ?? {}) as Record<string, any>
      switch (env.type) {
        case 'ui.welcome': {
          const w = p as unknown as UiWelcome
          const incomingProviders = w.providers ?? []
          setDevice(w.device ?? EMPTY_DEVICE)
          setSession(w.session ?? EMPTY_SESSION)
          setProviders(incomingProviders)
          setDefaultProvider(w.default_provider ?? null)
          setSelectedProvider((prev) => {
            const sessionProvider = w.session?.active ? w.session.provider : null
            if (sessionProvider) return sessionProvider
            const providerAvailable = (name: string | null | undefined) =>
              Boolean(name) && incomingProviders.some((p) => p.name === name && p.available)
            if (providerAvailable(prev)) return prev
            const preferred = w.default_provider ?? null
            if (providerAvailable(preferred)) return preferred
            return incomingProviders.find((p) => p.available)?.name ?? preferred
          })
          setConversation(w.session?.conversation ?? [])
          setCaptureReady(false)
          setPartialTranscript('')
          setStreamingText('')
          break
        }
        case 'device.status': {
          const d = (p.device ?? { online: false }) as DeviceSnapshot
          setDevice(d)
          if (!d.online && pressingRef.current) {
            pressingRef.current = false
            setPressing(false)
            setCaptureReady(false)
          }
          break
        }
        case 'session.started': {
          const st = p as unknown as SessionStatePayload
          setSession({ ...st, conversation: [] })
          if (st.provider) setSelectedProvider(st.provider)
          setConversation([])
          setPartialTranscript('')
          setStreamingText('')
          setCaptureReady(false)
          setError(null)
          break
        }
        case 'session.state': {
          const st = p as unknown as SessionStatePayload
          setSession((prev) => ({ ...prev, ...st }))
          setCaptureReady((ready) => (st.state === 'RECORDING' ? ready : false))
          break
        }
        case 'session.stopped': {
          setSession((prev) => ({
            ...prev,
            active: false,
            state: 'IDLE',
            stream_id: null,
            error: null,
            provider: null,
            simulated: null,
          }))
          setCaptureReady(false)
          setPartialTranscript('')
          setStreamingText('')
          if (pressingRef.current) {
            pressingRef.current = false
            setPressing(false)
          }
          break
        }
        case 'audio.capture.ready': {
          setCaptureReady(true)
          setPartialTranscript('')
          setStreamingText('')
          setError(null)
          setNotice(null)
          break
        }
        case 'transcript.partial':
          setPartialTranscript(String(p.text ?? ''))
          break
        case 'transcript.final':
          setPartialTranscript('')
          break
        case 'response.text.delta':
          setStreamingText(typeof p.text === 'string' ? p.text : (prev) => prev + String(p.delta ?? ''))
          break
        case 'response.completed':
          setStreamingText('')
          setCaptureReady(false)
          break
        case 'conversation.entry': {
          const entry = p as unknown as ConversationEntry
          setConversation((prev) => (prev.some((e) => e.id === entry.id) ? prev : [...prev, entry]))
          break
        }
        case 'error':
          setError(String(p.message ?? p.code ?? '发生错误'))
          break
        case 'system.notice':
          setNotice(String(p.message ?? ''))
          break
        default:
          break
      }
    }

    const connect = () => {
      if (disposed) return
      setConnection('connecting')
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
      const ws = new WebSocket(`${proto}://${window.location.host}/ws/ui`)
      wsRef.current = ws
      ws.onopen = () => {
        if (disposed) return
        setConnection('open')
        ws.send(makeEnvelope('ui.hello', { client: 'web-console', version: 1 }))
      }
      ws.onmessage = (ev) => {
        if (typeof ev.data === 'string') handleMessage(ev.data)
      }
      ws.onerror = () => {
        // onclose will handle reconnection
      }
      ws.onclose = () => {
        if (wsRef.current === ws) wsRef.current = null
        if (disposed) return
        setConnection('closed')
        if (pressingRef.current) {
          pressingRef.current = false
          setPressing(false)
          setCaptureReady(false)
        }
        reconnectTimer.current = window.setTimeout(connect, 1500)
      }
    }

    connect()
    return () => {
      disposed = true
      if (reconnectTimer.current !== null) window.clearTimeout(reconnectTimer.current)
      wsRef.current?.close()
      wsRef.current = null
    }
  }, [])

  const startPtt = useCallback(() => {
    if (pressingRef.current) return
    if (connection !== 'open') {
      setError('尚未连接到服务器')
      return
    }
    if (!device.online) {
      setError('Microduck 离线，无法开始录音')
      return
    }
    if (session.state !== 'IDLE') {
      setError(`当前状态为 ${session.state}，请等本轮结束`)
      return
    }
    if (send('ptt.start', selectedProvider ? { provider: selectedProvider } : {})) {
      pressingRef.current = true
      setPressing(true)
      setError(null)
      setNotice(null)
    }
  }, [connection, device.online, session.state, selectedProvider, send])

  const stopPtt = useCallback(() => {
    if (!pressingRef.current) return
    pressingRef.current = false
    setPressing(false)
    send('ptt.stop', {})
  }, [send])

  stopPttRef.current = stopPtt

  useEffect(() => {
    const onBlur = () => stopPttRef.current()
    const onVisibility = () => {
      if (document.hidden) stopPttRef.current()
    }
    window.addEventListener('blur', onBlur)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      window.removeEventListener('blur', onBlur)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [])

  const startSession = useCallback(() => {
    send('session.start', selectedProvider ? { provider: selectedProvider } : {})
  }, [selectedProvider, send])

  const stopSession = useCallback(() => {
    if (pressingRef.current) {
      pressingRef.current = false
      setPressing(false)
    }
    send('session.stop', {})
  }, [send])

  const selectProvider = useCallback((name: string) => {
    setSelectedProvider(name)
  }, [])

  return {
    connection,
    device,
    session,
    providers,
    defaultProvider,
    selectedProvider,
    conversation,
    partialTranscript,
    streamingText,
    captureReady,
    pressing,
    error,
    notice,
    startPtt,
    stopPtt,
    startSession,
    stopSession,
    selectProvider,
  }
}
