import type { ProviderStatus, SessionSnapshot } from '../types/protocol'
import { providerName, asString } from '../lib/format'
import { Icon } from './Icons'

interface Props {
  providers: ProviderStatus[]
  defaultProvider: string | null
  selectedProvider: string | null
  session: SessionSnapshot
  onSelectProvider: (name: string) => void
}

function providerSubline(p: ProviderStatus): string {
  const details = p.details ?? {}
  if (p.name === 'qwen') {
    if (!p.available) return p.reason || '配置不完整'
    return [asString(details.model), asString(details.region)].filter(Boolean).join(' · ') || 'Qwen-Audio-Realtime'
  }
  if (p.name === 'mock') return '本地模拟音频 · 不进行语音识别'
  return p.simulated ? '模拟 Provider' : '配置状态来自后端'
}

export function ProviderStatusCard({
  providers,
  defaultProvider,
  selectedProvider,
  session,
  onSelectProvider,
}: Props) {
  const liveProvider = session.active ? session.provider : null
  const pickerValue = session.active && session.provider ? session.provider : (selectedProvider ?? '')
  const defaultProviderStatus = providers.find((p) => p.name === defaultProvider)
  const selectedProviderLabel = providerName(selectedProvider)
  return (
    <article id="provider" className="glass-card status-card provider-card" aria-labelledby="provider-heading">
      <div className="card-head">
        <div>
          <div className="eyebrow">MODEL ROUTING</div>
          <h2 id="provider-heading">Provider 状态</h2>
        </div>
        <span className="card-glyph" aria-hidden="true">
          <Icon name="provider" size={20} />
        </span>
      </div>

      <div className="provider-list">
        {providers.length === 0 ? <div className="muted">尚未收到 Provider 状态</div> : null}
        {providers.map((p) => {
          const isDefault = p.name === defaultProvider
          const isLive = Boolean(session.active && liveProvider === p.name)
          return (
            <div
              className={`provider-row ${p.available ? '' : 'provider-row-unavailable'}`}
              data-provider={p.name}
              data-live={isLive ? 'true' : 'false'}
              key={p.name}
            >
              <div className={`provider-icon provider-icon-${p.name}`} aria-hidden="true">
                <Icon name={p.name === 'qwen' ? 'provider' : 'bot'} size={18} />
              </div>
              <div className="provider-copy">
                <div className="provider-name">
                  {providerName(p.name)}
                  {p.simulated ? <span className="tag tag-mock">模拟</span> : null}
                  {isDefault ? <span className="tag tag-provider">默认</span> : null}
                  <span className={`tag ${p.available ? 'tag-ok' : 'tag-blocked'}`}>
                    {p.available ? (p.simulated ? '可用' : '配置完整') : '离线 / BLOCKED'}
                  </span>
                </div>
                <div className="provider-detail" title={providerSubline(p)}>
                  {providerSubline(p)}
                </div>
                {!p.available && p.reason ? <div className="provider-reason">{p.reason}</div> : null}
              </div>
              <div className="provider-live-col">
                {p.name === 'qwen' ? (
                  isLive ? (
                    <span className="live-chip live-chip-on">
                      <span className="live-dot" aria-hidden="true" />
                      会话已连接
                    </span>
                  ) : (
                    <span
                      className="live-chip live-chip-idle"
                      title={
                        p.available
                          ? '配置完整只表示前置条件就绪；当前没有 QwenRealtime 活动会话'
                          : '当前没有 QwenRealtime 连接'
                      }
                    >
                      <span className="live-dot" aria-hidden="true" />
                      未连接
                    </span>
                  )
                ) : isLive ? (
                  <span className="live-chip live-chip-warm">
                    <span className="live-dot" aria-hidden="true" />
                    模拟会话
                  </span>
                ) : (
                  <span className="live-chip live-chip-idle">
                    <span className="live-dot" aria-hidden="true" />
                    模拟模式
                  </span>
                )}
              </div>
            </div>
          )
        })}
      </div>

      <label className="provider-picker">
        <span>新会话 Provider</span>
        <select
          aria-label="选择会话 Provider"
          value={pickerValue}
          onChange={(e) => onSelectProvider(e.target.value)}
          disabled={Boolean(session.active) || providers.length === 0}
        >
          {!pickerValue ? (
            <option value="" disabled>
              请选择
            </option>
          ) : null}
          {providers.map((p) => (
            <option key={p.name} value={p.name} disabled={!p.available}>
              {providerName(p.name)}
              {p.name === 'mock' ? '（模拟模式）' : p.available ? '' : '（离线）'}
            </option>
          ))}
        </select>
      </label>
      {session.active ? <div className="muted provider-lock">会话进行中，结束会话后可切换 Provider。</div> : null}
      {defaultProviderStatus && !defaultProviderStatus.available ? (
        <div className="provider-warning">
          {selectedProvider && selectedProvider !== defaultProvider
            ? `默认 Provider ${providerName(defaultProvider)} 离线/不可用，已回退到 ${selectedProviderLabel}${
                selectedProvider === 'mock' ? '（模拟模式，不进行真实语音识别）' : ''
              }。`
            : `Provider ${providerName(defaultProvider)} 离线/不可用；请选择可用的 MockProvider 进行工程测试。`}
        </div>
      ) : null}
    </article>
  )
}
