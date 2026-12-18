import { Icon } from './Icons'

export function SettingsCard({
  reduceMotion,
  onToggleReduceMotion,
}: {
  reduceMotion: boolean
  onToggleReduceMotion: () => void
}) {
  return (
    <section id="settings" className="glass-card settings-card" aria-labelledby="settings-heading">
      <div className="card-head">
        <div>
          <div className="eyebrow">CONSOLE PREFERENCES</div>
          <h2 id="settings-heading">设置</h2>
        </div>
        <span className="card-glyph" aria-hidden="true">
          <Icon name="motion" size={19} />
        </span>
      </div>

      <div className="setting-row">
        <div className="setting-copy">
          <div className="setting-title">减少动态效果</div>
          <p>关闭声场、光晕与过渡动画，适合低性能设备或演示环境。系统 prefers-reduced-motion 始终生效。</p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={reduceMotion}
          aria-label="减少动态效果"
          className={`toggle ${reduceMotion ? 'toggle-on' : ''}`}
          onClick={onToggleReduceMotion}
        >
          <span className="toggle-thumb" aria-hidden="true" />
        </button>
      </div>

      <dl className="setting-facts">
        <div>
          <dt>音频链路</dt>
          <dd>24 kHz · Mono · S16LE</dd>
        </div>
        <div>
          <dt>传输帧</dt>
          <dd>20 ms · 960 bytes</dd>
        </div>
        <div>
          <dt>交互模式</dt>
          <dd>Push-to-Talk · Half-duplex</dd>
        </div>
        <div>
          <dt>控制台协议</dt>
          <dd>WebSocket envelope v1</dd>
        </div>
      </dl>
    </section>
  )
}
