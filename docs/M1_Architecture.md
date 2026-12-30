# M1 工程架构

> **安全技能扩展（2026-12-25，用户批准）**：在保持“笔记本后端 + 设备 Audio Bridge”
> 模式下加入不产生位移的 `quack`、`nod`、`shake_head`、`look_forward`、
> `look_at_person` Function Calling 技能。它们经受限的白名单 `robot.head`/`robot.sound`
> 调 robotd，不改变 M1 音频/PTT 主链路，也不开放行走/站立等运动；`look_at_person`
> 只用既有 mediad `/frame` 在内存中检测人脸。详见 [Safe_Skills.md](Safe_Skills.md)；
> 下文“范围外”的视觉/机器人控制条目仍表示不新增自主运动或修改既有服务。

> **M1.1 更新（2026-12-18）**：Qwen Provider 已改为官方 Qwen-Audio-Realtime 路径——`qwen-audio-3.1-realtime-flash/plus`、北京/新加坡 workspace Endpoint、PTT `turn_detection=null`、输入 16 kHz PCM16（笔记本内 24k→16k 抗混叠重采样）、输出 24 kHz PCM16。真实云端会话因缺少 API Key/Workspace/模型仍为 **BLOCKED**；详见 [M1.1 验证报告](M1_1_Qwen_Realtime_Validation_Report.md)。M1-Core 架构与设备侧 24 kHz 协议未变。

## 1. 目标与范围

M1 在现有 Microduck 上增加一套**独立**的 AI Companion 语音链路：

```text
用户按住网页 PTT
  → 笔记本 /ws/ui 收到 ptt.start
  → FastAPI SessionManager 发送 capture.start
  → Microduck Audio Bridge 只读检查 duck-echo → 打开 arecord → 丢弃 300 ms
  → 回复 audio.capture.ready（网页此时显示“请开始说话”）
  → 右声道 → FIR 低通 + 2:1 抽取 → 24 kHz mono S16_LE → Binary Frame → /ws/device
  → 笔记本 AudioRouter 校验序号 → Provider.send_audio()
  → MockProvider（模拟）或 QwenRealtimeProvider（输入 24k→16k 抗混叠重采样）
  → response.text.delta → 网页；response.audio.chunk → playback.start + Binary Frame
  → Audio Bridge aplay 播放（24 kHz mono）→ audio.playback.finished
  → 网页显示对话，会话回到 IDLE
```

范围外（M2+）：唤醒词、AEC、全双工打断、摄像头/视觉、自主运动、本地大模型、修改 duck-echo/robotd/padd/mediad。

## 2. 拓扑与信任边界

```text
┌──────────────────────────── 可信局域网 (192.168.1.0/24) ────────────────────────────┐
│                                                                                      │
│   Microduck (192.168.1.111, Wi‑Fi)                     Windows 笔记本 (192.168.1.110) │
│   ┌─────────────────────────────┐                      ┌──────────────────────────────┐│
│   │ audio_bridge (radxa)        │  WebSocket 外连      │ FastAPI + Uvicorn :8000      ││
│   │  arecord/aplay (独占)       │ ───────────────────▶ │  /ws/device  Bearer Token    ││
│   │  duck-echo control.sock     │                      │  /ws/ui (本机/受信局域网)     ││
│   │  (只读 status)              │                      │  /api/*                      ││
│   └─────────────────────────────┘                      │  DeviceManager               ││
│            adder: robotd/padd/mediad/duck-echo         │  SessionManager              ││
│            (原服务不动；AI 会话期 duck-echo 保持待机)   │  AudioRouter / ProviderMgr   ││
│                                                         │  Web Console (React dist)    ││
│                                                         └──────────────┬───────────────┘│
└────────────────────────────────────────────────────────────────────────┼────────────────┘
                                                                         │ 出站（可选）
                                                                         ▼
                                                     Alibaba Cloud Model Studio (Qwen-Audio-Realtime)
                                                     Beijing / Singapore only (workspace-scoped endpoint)
```

- 设备不开放任何入站端口，只主动连接笔记本。
- `/ws/device` 唯一鉴权方式是 `Authorization: Bearer <MICRODUCK_DEVICE_TOKEN>`（环境变量）。
- M1 的 Web Console 与 `/ws/ui` 无独立 Token；使用独立局域网/便携路由器，不要暴露到公网。
- 防火墙仅允许 Microduck 的 IP 访问笔记本 TCP 8000（M1 专用规则 `Microduck-M1-Backend-8000`）。

## 3. Microduck Device Layer（`device/audio_bridge`）

运行环境：Armbian 26.2.1、Python 3.13、radxa 用户；不安装额外包（标准库 + 已有 PyYAML）；前台运行，不创建 systemd 单元。

### 3.1 文件职责

| 文件 | 职责 |
|---|---|
| `main.py` | `DeviceBridge`：WebSocket 连接/重连、消息分发、心跳、状态机、duck-echo 门禁、会话回调、日志 |
| `audio_capture.py` | `CaptureSession`：独占 `arecord` 子进程线程；丢弃启动 300 ms；20 ms 分帧；错误/停止/断连清理；质量指针 |
| `audio_playback.py` | `PlaybackSession`：独占 `aplay`；打开重试；流式写入队列；序号校验；自然结束/中止 |
| `audio_processor.py` | `extract_channel`（右声道）、`Decimator`（95 阶 FIR 低通 + 2:1 抽取）、`PcmStreamProcessor`、`AudioQualityMeter` |
| `ws_client.py` | 纯标准库 RFC6455 客户端（掩码、文本/二进制、分片、ping/pong、close；`ws://`/`wss://`） |
| `device_state.py` | 线程安全状态（IDLE/PREPARING/CAPTURING/PLAYING/BUSY/ERROR）与计数/质量指标 |
| `config.py` | YAML 配置加载/校验；token 不进入 `repr`/日志 |

### 3.2 状态机（设备）

```text
IDLE ──capture.start──▶ PREPARING ──300ms 丢弃完成──▶ CAPTURING ──capture.stop──▶ IDLE
IDLE ──playback.start──▶ PREPARING ──aplay 打开──▶ PLAYING ──playback.stop(finished)──▶ IDLE
任意状态 ──错误/WebSocket 断开──▶ IDLE（子进程终止、ALSA 释放）
```

并发命令（CAPTURING/PLAYING/PREPARING 时再来 capture.start/playback.start）→ `device.error{BUSY}`。
桥接器在 `stop`/错误/断连后始终调用 `CaptureSession.stop` + `join` / `PlaybackSession.abort` + `join`，保证 `arecord`/`aplay` 退出。

### 3.3 采集链路

1. 检查 `duck-echo`（只读 `status`）：`ok=true` 且 `listening=false`、`music=false`，否则 `DUCK_ECHO_BUSY` 拒绝。
2. 启动 `arecord -D plughw:CARD=aic3104,DEV=0 -t raw -f S16_LE -c 2 -r 48000`；EBUSY 时最多 3 次、200/500/1000 ms 退避。
3. 丢弃 `capture_rate × discard_ms/1000 = 14400` 帧（300 ms = 57,600 bytes）。
4. 丢弃完成后才回调 `audio.capture.ready`/`audio.capture.started`；随后每 20 ms（960 帧立体声）读一帧。
5. 取右声道（index 1）；左声道丢弃（硬件上始终为 0）。
6. 95 阶 Hamming 窗 sinc 低通（`fs_out/2 × 0.90 = 10.8 kHz`；实测 12 kHz 处 -59.8 dB，15/18/22 kHz 约 -62~-64 dB）+ 2:1 抽取 → 24 kHz mono。
7. 输出 PCM 的 RMS/峰值/削波与前 100 ms 的 RMS/峰值（`AudioQualityMeter`），随 `audio.capture.stopped` 上报；后端记入 `last_turn.capture_quality`。
8. 每 20 ms 输出帧 = 960 bytes PCM；加 4 字节大端序号发送；停止时回复 `audio.capture.stopped`。

### 3.4 播放链路

1. `playback.start` → duck-echo 只读检查（同上）→ 启动 `aplay -D plughw:CARD=aic3104,DEV=0 -t raw -f S16_LE -c 1 -r 24000`，EBUSY 有限重试（200/500/1000 ms）。
2. aplay 成功打开后回复 `audio.playback.started`；Binary Frame 进入队列，writer 线程写 stdin。
3. 序号从 0 严格连续；payload 偶数、≤4096 bytes；总时长上限 60 s。
4. `playback.stop reason=finished`：入队结束标记，writer 排空并关闭 stdin，等待 aplay 自然退出后回复 `audio.playback.finished`。
5. 其他原因/错误：终止 aplay 并释放设备，回复 `audio.playback.finished`（reason=error/…）。

### 3.5 断连与重连

- WebSocket 断开/错误/发送失败：立即 `capture.stop("disconnected")`、`playback.abort("disconnected")`、`join` 线程、关闭 socket；状态回 IDLE；随后 1→2→4→8→16→30 s 退避重连；收到 `device.welcome` 重置退避。
- 真实测试：后端在采集中被杀 → 设备在 1 s 内记录 `capture stopped reason=error` 与 `disconnected; local audio resources released`，`arecord` 消失、`pcm0c/pcm0p` 为 `closed`；后端恢复后自动重连。

### 3.6 安全门禁

- 只调用 `/run/duck-echo/control.sock` 的 `{"method":"status"}`（超时 1.5 s）；不调用 `set`/`microphone`。
- 状态不可读、`listening=true`、`music=true` 一律拒绝 AI 采集/播放。
- 不启动/停止/重启任何既有服务，不改 systemd，不改混音器。

## 4. Laptop AI Backend（`backend/app`）

### 4.1 模块

| 模块 | 职责 |
|---|---|
| `main.py` | FastAPI app、lifespan 组装依赖、`/ws/ui` WebSocket、静态前端托管、启动日志 |
| `config.py` | 从环境/`.env` 读取设置；token 不进入 `repr`；`public_summary()` 安全摘要 |
| `api/health.py` | `GET /api/health`、`GET /api/providers` |
| `api/device.py` | `GET /api/device`、`WS /ws/device` |
| `api/session.py` | `GET/POST /api/session*` |
| `core/device_manager.py` | 设备鉴权、hello 注册、心跳/超时/替换连接、消息分发、命令发送、快照 |
| `core/session_manager.py` | 会话与 PTT 轮次生命周期、状态机、Provider 事件消费、播放流水线、对话记录、指标、错误恢复 |
| `core/audio_router.py` | 二进制帧校验（4 字节序号+20 ms PCM）、60 s 上限、播放帧构造、可选调试录音（默认关） |
| `core/event_manager.py` | `UIBus`：/ws/ui 客户端注册与广播 |
| `providers/base.py` | Provider 抽象：connect/start_session/send_audio/finish_input/receive_events/close + 事件队列 |
| `providers/mock_provider.py` | 无 ASR 的固定模拟文本 + 3.603 s 预置 24 kHz mono 音频（不发送 transcript.*，全部 `simulated=true`） |
| `providers/qwen_realtime.py` | 阿里云 DashScope RealTime SDK 适配器（Qwen-Audio 协议）；前置条件检查/blockers；`session.created/updated` 握手等待；16k 输入重采样；SDK 事件 → 统一事件映射 |
| `providers/audio_resampler.py` | 24 kHz → 16 kHz mono S16_LE 纯标准库多相加窗 sinc FIR 抗混叠重采样（191 taps / 7.2 kHz cutoff / 3:2） |
| `providers/manager.py` | Provider 注册/状态/创建；Qwen 未配置时创建即抛 `ProviderUnavailable` |
| `models/events.py` | 信封、消息类型常量、统一 ProviderEvent |
| `models/session.py` | SessionState、ConversationEntry、ProviderStatus、SessionSnapshot |

### 4.2 会话状态机（后端）

```text
IDLE ──ptt.start──▶ PREPARING ──audio.capture.ready──▶ RECORDING
RECORDING ──audio.capture.stopped（有音频）──▶ PROCESSING
PROCESSING ──首个 response.audio.chunk──▶ PLAYING
PLAYING ──response.completed + playback.finished──▶ IDLE
PREPARING/RECORDING ──capture.stopped（无音频/取消）──▶ IDLE
任意 ──provider.error / 帧错误 / 设备错误 / 断连──▶ IDLE（保留会话，可重试）
```

- 同一设备同一时刻只允许一个活动会话、一轮一个 stream_id（`cap-…`）和 playback stream_id（`pb-…`）。
- 自动创建：首个 `ptt.start` 若无会话，按默认 Provider（`AI_PROVIDER`）创建。
- 每个 `capture.stopped` 只触发一次 `finish_input`；重复/错配 stream 的停止事件被忽略。
- 播放：首个 `response.audio.chunk` 时发送 `playback.start`，等待 `audio.playback.started`（5 s 超时）后按 20 ms 帧、序号从 0 发送；`response.completed` 后入队 None，等待 `audio.playback.finished`，然后才置 IDLE。
- 所有异常路径：`_abort_turn` 清理轮次、尽力发送 capture.stop/playback.stop、取消播放任务、重置状态为 IDLE，并在 UI 报错。
- 对话记录仅内存（上限 200 条），不持久化；调试录音默认关闭。

### 4.3 计费/时延指标

`response.completed.metrics` 及 `GET /api/session.last_turn` 包含：
`capture_frames/bytes/seconds`、`capture_quality{rms_dbfs,peak_dbfs,clipped_samples,first_100ms_rms_dbfs,first_100ms_peak_dbfs,samples}`、`playback_frames/bytes/seconds`、
`timing{capture_ready_ms,capture_stopped_ms,first_text_ms,first_audio_ms,total_ms}`、`provider_metadata`（标量字段）与 `simulated`。

## 5. Web Console（`web/`）

- React 19 + TypeScript + Vite 8；构建产物由 FastAPI 从 `web/dist` 托管（`/`）；开发模式 `pnpm dev` 代理 `/api`、`/ws` 到 `:8000`。
- `src/hooks/useCompanion.ts`：WebSocket 自动重连、消息归约、PTT 状态机、全局 blur/visibility 释放、键盘支持。
- `src/App.tsx`：三块区域（设备状态、语音交互、对话+调试信息）。
- 交互与安全：
  - 指针按下发送 `ptt.start`；只有收到 `audio.capture.ready` 且 `session.state=RECORDING` 才显示“请开始说话”；松开/取消/失去捕获/失焦/页面隐藏都会 `ptt.stop`。
  - 空格/回车按住等价；按钮禁用逻辑只影响视觉（按下期间不切换 disabled，避免指针捕获被浏览器取消）。
  - 对话条目显示角色、Provider、时间、模拟标记；用户转写区仅由真实 `transcript.*` 事件驱动，Mock 模式下不会出现伪造语音识别文本。
- Provider 状态区显示 Qwen 的离线/BLOCKED 原因，并提供新会话 Provider 选择；后端默认 Provider 不可用时自动回退到可用的 MockProvider（明确标“模拟模式”）并显示降级提示；调试区显示 session id、最近一采/放字节数、首文本/首音频时延、已完成轮次、心跳。
- 真实浏览器测试：`tests/integration/web_e2e.py`（Chrome headless via Playwright）验证鼠标按住+空格键两轮。

## 6. Provider 抽象与 Qwen 状态

- 统一事件：`transcript.partial/final`、`response.text.delta`、`response.audio.chunk`、`response.completed`、`provider.error`。
- MockProvider：无网络；不进行 ASR；固定文本与预置 24 kHz PCM；每次生成带 `simulated=true` 元数据。
- QwenRealtimeProvider：`dashscope>=2.1.6`（当前 venv 为 2.1.6；SDK 自动识别 `qwen-audio-*` 为 `qwen_audio` 协议）；`Client(api_key, workspace, region)` + `client.audio.realtime.connect(model=..., workspace=...)`；PTT 手动模式（`turn_detection=null`、`enable_turn_detection=False`、`commit`+`create_response`）；北京/新加坡 workspace Endpoint 由 SDK 按 region+workspace 生成，`?model=` 由 SDK 追加。
- 音频格式：模型输入 `pcm` = 16 kHz / 16-bit / mono；设备到 Provider 的 24 kHz PCM 在 provider 内重采样为 16 kHz 后通过 `append_audio` 上传；模型输出 `pcm` = 24 kHz / 16-bit / mono，provider 按原样发出 `response.audio.delta`，设备播放侧不变。
- 握手：连接后守护线程读取 SDK 事件；provider 等待 `session.created`，发送包含 `modalities`、`input_audio_format=pcm`、`output_audio_format=pcm`、`turn_detection=null`、`input_audio_transcription={}` 以及可选 `voice`/`instructions` 的 `session.update`，再等待 `session.updated` 后才允许发送音频。握手超时/错误抛 `ProviderError`。
- 配置项：`DASHSCOPE_API_KEY`、`QWEN_WORKSPACE_ID`、`QWEN_REGION`（只允许 `cn-beijing` / `ap-southeast-1`）、`QWEN_MODEL`（只允许 `qwen-audio-3.1-realtime-flash` / `qwen-audio-3.1-realtime-plus`），可选 `QWEN_WS_URL`/`QWEN_VOICE`/`QWEN_INSTRUCTIONS`。`QWEN_WS_URL` 仅作显式覆盖；正常使用留空，由 region+workspace 推导官方 Endpoint。
- 任何一项缺失/不合法：`status().available=false` 并给出原因，`create("qwen")` 抛 `ProviderUnavailable`；不会发起网络请求。区域校验明确拒绝 `us-east-1`（官方 Qwen-Audio-Realtime 当前仅北京/新加坡）。
- 轮次保护：`send_audio` 在每轮 `sequence_number == 0` 时重置本地重采样器；若上一轮在 `finish_input` 前被中止，会调用 SDK 的 `input_audio_buffer.clear` 丢弃远端未提交输入，避免轮次串音。
- **真实会话未测试（BLOCKED）**：当前本地缺少 `DASHSCOPE_API_KEY` / `QWEN_WORKSPACE_ID` / `QWEN_MODEL`。只有离线 SDK wire check、事件映射与重采样单测；真实 `session.created/updated`、ASR/回答/音频和端到端效果尚未验证。详见 [M1.1 验证报告](M1_1_Qwen_Realtime_Validation_Report.md)。

## 7. 与既有机器人系统的关系

- `robotd`、`padd`、`mediad`、`duck-echo`、`microduck-studio` 均未修改、未停止、未重启（实测 `NRestarts=0`；`duck-echo` 始终 `listening=false`）。
- 运动控制完全未触及；Audio Bridge 不包含 robotd 客户端。
- 正常演示时 duck-echo 保持开机后的默认待机；若用户按 R3 启动本地语音，AI PTT 会被拒绝（`DUCK_ECHO_BUSY`）。M2 如果要求共存，需要设计显式的互斥/handoff 协议并经用户安全评审。

## 8. 已知限制 / 设计取舍

1. **独占 ALSA**：不采用 `dmix/dsnoop`（M0 未验证，且 duck-echo 用 `plughw`）；Bridge 串行占用设备避免混音/回采问题。
2. **PTT**：不做 AEC/全双工；后续 M2 若做连续对话，需要考虑扬声器回采、风扇噪声与启动瞬态。
3. **无 TLS/UI 鉴权**：受信局域网；M2 可加 wss 反向代理与 UI 登录。
4. **真实 Wi‑Fi 断网未破坏性测试**：只测试了后端/WS 断开、进程重启；设备重连逻辑已实测。
5. **Qwen 适配器未真实联调**：完成了官方协议/模型/地域对齐、SDK 2.1.6 `session.update` 离线 wire 校验、16k 输入重采样与事件映射单测；真实云端会话仍因无凭据而 BLOCKED。官方区域仅北京/新加坡，不支持美国弗吉尼亚区域。
6. **Mock 音频固定 3.6 s**：验收时用于证明完整播放（181 帧），不代表真实 TTS 延迟。
7. **设备端依赖**：仅标准库 + PyYAML（设备已有）；没有新增 pip 包。
