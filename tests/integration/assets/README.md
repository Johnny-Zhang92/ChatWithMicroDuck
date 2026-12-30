# Fresh Qwen smoke-test phrases

These two WAV files were generated on **2026-12-18** with the local Windows SAPI
voices (Huihui zh-CN / Zira en-US). They are fresh, synthetic, non-sensitive test
utterances for the M1.1 stage-1 Qwen smoke test; they are **not** the M0 recordings
and are not previous user captures.

| File | Phrase | Voice | Format |
|---|---|---|---|
| `qwen_smoke_zh.wav` | 你好，请用一句话介绍你自己。 | Microsoft Huihui Desktop | 24 kHz, mono, 16-bit PCM |
| `qwen_smoke_en.wav` | Hello, please introduce yourself in one short sentence. | Microsoft Zira Desktop | 24 kHz, mono, 16-bit PCM |
| `qwen_skill_nod_zh.wav` | 请点点头。 | Microsoft Huihui Desktop | 24 kHz, mono, 16-bit PCM |
| `qwen_skill_quack_zh.wav` | 请嘎一声。 | Microsoft Huihui Desktop | 24 kHz, mono, 16-bit PCM |

The two `qwen_skill_*` files were generated on 2026-12-25 with the same local
Windows SAPI Huihui voice for the Function Calling smoke test. They are
synthetic and contain no user recordings.

The smoke test expects 24 kHz mono 16-bit WAV input and uploads the provider's
16 kHz resampled PCM to Qwen. Re-generate with Windows SAPI if needed; do not
replace these with old recordings or sensitive speech. The actual cloud smoke
test remains BLOCKED until the laptop backend has local Qwen credentials.
