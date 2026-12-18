export type WaveMode = 'idle' | 'recording' | 'playing'

const BARS = [28, 44, 66, 42, 84, 38, 60, 92, 52, 74, 40, 64, 48, 78, 34, 58]

/**
 * Deliberately a state visualiser, not an amplitude meter. The current backend
 * does not stream per-frame RMS to the web console, so bars animate only in
 * response to real session state (recording/playing). No invented level data.
 */
export function AudioWaveform({ mode, side }: { mode: WaveMode; side: 'left' | 'right' }) {
  const label = mode === 'recording' ? '录音中' : mode === 'playing' ? '播放中' : '待机'
  return (
    <div
      className={`waveform waveform-${side} waveform-${mode}`}
      role="img"
      aria-label={`声场状态动效：${label}（非实时振幅）`}
      title="状态声场动效：随录音/播放状态联动；当前接口不提供实时音频振幅"
    >
      <div className="waveform-bars" aria-hidden="true">
        {BARS.map((height, index) => (
          <span
            key={index}
            className="wave-bar"
            style={{ height: `${height}px`, animationDelay: `${index * -0.09}s` }}
          />
        ))}
      </div>
    </div>
  )
}
