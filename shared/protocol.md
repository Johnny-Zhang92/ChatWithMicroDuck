# Microduck AI Companion — M1 通信协议（v1）

适用范围：Microduck Audio Bridge（设备）↔ FastAPI Backend（笔记本），以及 Backend ↔ Web Console。
本文档与代码中的 `app/models/events.py`、`device/audio_bridge/main.py` 保持一致。

## 1. 传输与鉴权

| 项目 | 约定 |
|---|---|
| 设备↔后端 | WebSocket `ws://<laptop>:8000/ws/device` |
| 前端↔后端 | WebSocket `ws://<laptop>:8000/ws/ui`（同源，生产环境由 FastAPI 托管静态页） |
| 设备认证 | WebSocket 握手请求头 `Authorization: Bearer <MICRODUCK_DEVICE_TOKEN>`；**不接受 URL 查询参数**；Token 不写日志、不进入消息 payload、不进入前端 |
| 前端认证 | M1 限本机/可信局域网访问；未加 UI 级 Token（见 §8 风险） |
| 设备角色 | 设备主动外连笔记本；设备不开放任何入站端口 |
| 心跳 | 设备每 5 s 发送 `device.heartbeat`；后端 15 s 无任何消息判定掉线并关闭连接（4408）；后端约每 10 s 发送 `device.ping` |
| 重连 | 设备指数退避 1→2→4→8→16→30 s；收到 `device.welcome` 后重置退避 |

## 2. 消息信封

所有控制消息为 JSON 文本帧：

```json
{
  "version": 1,
  "type": "device.hello",
  "message_id": "uuid-or-unique-string",
  "timestamp": 1765960000000,
  "payload": {}
}
```

- `version`：固定为 1；不匹配视为协议错误。
- `timestamp`：Unix 毫秒（设备与笔记本均为 UTC 纪元毫秒；不要求时钟同步，仅用于日志/展示）。
- `type`：见 §3–§5。
- `payload`：JSON 对象；未知字段忽略，未知 `type` 记录日志并返回错误（设备侧忽略或返回 `server.error`）。

## 3. 设备 ↔ 后端消息（`/ws/device`）

### 3.1 设备 → 后端

| `type` | `payload`（关键字段） | 说明 |
|---|---|---|
| `device.hello` | `device_id`, `name`, `version`, `hostname`, `capabilities{capture{device,native_rate,native_channels,active_channel,discard_ms}, playback{device,rate,channels,sample_format}, transport{sample_rate,channels,sample_format,chunk_ms,binary_header}, duck_echo_control:"read_only_status"}` | 连接后的第一条消息，5 s 内必须到达 |
| `device.heartbeat` | `{state, active_stream, active_kind, metrics, duck_echo}` | 每 5 s；os 详见 §3.3 |
| `device.status` | 同 heartbeat | 设备状态变化时立即发送（如 IDLE↔PREPARING 等） |
| `device.pong` | `{ping_id}` | 回应 `device.ping` |
| `audio.capture.ready` | `{stream_id, sample_rate:24000, channels:1, sample_format:"s16le", chunk_ms:20, discard_ms, sequence_number:0}` | **已丢弃启动瞬态 300 ms 之后**才发送；网页收到它才显示“请开始说话” |
| `audio.capture.started` | `{stream_id}` | 紧跟 `audio.capture.ready` |
| `audio.capture.stopped` | `{stream_id, reason, frames_sent, bytes_sent, sequence_number, audio_seconds, quality{rms_dbfs, peak_dbfs, clipped_samples, first_100ms_rms_dbfs, first_100ms_peak_dbfs, samples}}` | 关闭 arecord 并释放设备后发送；`reason`：`stopped`/`cancelled`/`error` |
| `audio.playback.started` | `{stream_id, sample_rate:24000, channels:1, sample_format:"s16le", chunk_ms:20, sequence_number:0}` | aplay 已成功打开设备后发送 |
| `audio.playback.finished` | `{stream_id, reason, frames_received, bytes_received, sequence_number, audio_seconds, error}` | `reason`：`finished`/`error`/`session_stop`/`disconnected` |
| `skill.result` | `{request_id, skill, ok, code?, message, duration_ms?}` | 对应一次 `skill.execute` 的结果；`ok=false` 时 `code` 说明拒绝/失败原因。仅运行白名单安全技能，**不是**通用 robotd 通道 |
| `device.error` | `{code, message, stream_id?}` | 如 `BUSY`、`DUCK_ECHO_BUSY`、`ALSA_BUSY`、`CAPTURE_FAILED`、`PLAYBACK_START_FAILED`、`PLAYBACK_FRAME_ERROR`、`PLAYBACK_SEQ_MISMATCH` |

#### 3.2 后端 → 设备

| `type` | `payload` | 说明 |
|---|---|---|
| `device.welcome` | `{server_time, heartbeat_interval_ms, device_timeout_seconds, protocol_version, audio_format}` | 注册成功后发送 |
| `device.ping` | `{ping_id}` | 心跳/存活探测 |
| `server.error` | `{code, message}` | 非致命协议错误（未知类型、格式错误等） |
| `capture.start` | `{stream_id, discard_ms:300, format{sample_rate:24000, channels:1, sample_format:"s16le", chunk_ms:20}}` | 请求独占麦克风；设备先只读查询 duck-echo，拒绝条件见 §6 |
| `capture.stop` | `{stream_id, reason:"user_stop"}` | 请求结束采集，设备停止 arecord 并释放设备 |
| `playback.start` | `{stream_id, format{...}}` | 请求独占扬声器；设备打开 aplay 后返回 `audio.playback.started` |
| `playback.stop` | `{stream_id, reason:"finished"}` | `finished` = 排空队列后自然结束；其他原因 = 立即终止（用于取消/错误/会话结束） |
| `skill.execute` | `{request_id, skill, arguments}` | 仅由后端安全技能执行器发送。`skill` 必须命中设备白名单，`arguments` 必须是 JSON 对象；无参技能通常传 `{}`。设备独立校验，绝不转发任意 `robotd` 方法 |

### 3.3 `device.heartbeat/status` 的 payload

```json
{
  "state": "IDLE | PREPARING | CAPTURING | PLAYING | BUSY | ERROR",
  "active_stream": "cap-... | pb-... | null",
  "active_kind": "capture | playback | null",
  "metrics": {
    "captures_completed": 0,
    "captures_failed": 0,
    "playbacks_completed": 0,
    "playbacks_failed": 0,
    "frames_captured": 0,
    "frames_played": 0,
    "last_capture_seconds": 0.0,
    "last_playback_seconds": 0.0,
    "last_capture_quality": null,
    "last_error": null
  },
  "duck_echo": {"ok": true, "listening": false, "music": false, "error": null}
}
```

### 3.4 安全机器人技能（2026-12-25 用户批准范围）

用户明确批准在保持笔记本后端模式下，为语音伙伴接入**不产生位移**的安全技能。范围仍是
Audio Bridge 的扩展，不是开放机器人控制面。

后端对模型暴露的 Function Calling 工具只有：

| 工具 | 效果 | 设备侧实现 |
|---|---|---|
| `quack` | 短促“嘎”声 | `robot.sound {"tag":"chirp"}`（桥接音频 IDLE 且 duck-echo 空闲时） |
| `nod` | 点头 | 连续 `robot.head` 通知，结束时回正 |
| `shake_head` | 摇头 | 连续 `robot.head` 通知，结束时回正 |
| `look_forward` | 头/摄像头回正前方 | `robot.head` 零位 |
| `look_at_person` | 把头部转向当前画面里最大的人脸 | 后端用现有 mediad `/frame` 做人脸几何检测，再经内部 `move_head` 小步转头 |

设备侧白名单另有内部 `move_head`（`delta_yaw`/`delta_pitch`，角度累计并夹在安全范围内），
只供后端 `look_at_person` 视觉闭环使用，**不作为模型工具暴露**。

硬性限制：

- 白名单只限上表五个设备技能；**不提供**走路、站立、坐下、翻滚、踢腿、手柄透传、任意
  `robotd` JSON-RPC、舵机写入、策略或电源变更。
- 每次技能先只读检查 `/run/duck-echo/control.sock` 的 `status`；忙/不可读则拒绝。
- 头部技能必须在 `robot.policies` / `robot.busStatus` 表明机器人已经直立、回中、
  扭矩确认、未坐姿且 `policy_enabled=true` 时执行；**桥接不会调用 `robot.enable`、
  `robot.init`、`robot.do`、`robot.stop` 或任何策略/运动方法**。未站稳时返回
  `robot_not_ready`。
- 点头/摇头/看前方在结束时一定发送零位头目标；`move_head` 目标累计夹紧；工作线程
  中断、WebSocket 断开或桥接退出时，若桥接移动过头，会尝试发送零位。若机器人当时
  已不在可控制状态，桥接只记录失败，绝不自行启动策略。
- `quack` 由设备机器人自身 `robot.sound` 外放，只在桥接状态为 IDLE（无采集/播放、
  duck-echo 空闲）时执行，避免与 Audio Bridge 的 aplay/arecord 重叠；除此之外不新增
  任何音频进程或 ALSA 所有者。
- `look_at_person` 从笔记本访问设备**既有** mediad `GET http://<device>:8080/frame`
  （可用 `MICRODUCK_CAMERA_URL` 覆盖）。不新增设备入站监听或端口；帧只在内存中处理，
  不落盘、不进日志。检测结果只有人脸框/分数，无身份、声纹或“谁在说话”的判断。
- 后端每轮最多执行 4 个工具调用、最多 4 轮工具往返；模型只根据工具结果如实报告。
  单轮可能因模型在工具调用前播报而出现第二段播放流：前一段正常播放结束后用新的
  `playback_stream_id` 继续，两个流各自仍满足 `playback.start → frames → playback.stop`
  顺序协议。

## 4. 音频帧（Binary Frame）

- 传输格式：PCM，**24000 Hz，单声道，16-bit，Little Endian（s16le）**。
- 每帧 = `4 字节大端无符号序号 sequence_number` + `20 ms PCM（480 samples = 960 bytes）`。
- 序号从 0 开始，每个 stream 独立递增 1；最后一帧可能不足 960 bytes（providers 返回的 WAV 长度不是 20 ms 整数倍时）。
- 接收端必须验证：
  - 长度 ≥ 4，payload 为偶数且 ≤ 4096 bytes（v1 约定 960 bytes）；
  - 序号严格等于期望值（不跳号、不重复）；
  - 一次 stream 总字节数不超过 60 s（2,880,000 bytes）。
- 序号不匹配/长度非法：后端返回 `error` 并中止本轮；设备发送 `device.error` 并释放 aplay。
- `audio.capture.ready/stopped`、`audio.playback.started/finished` 的 JSON 同时携带起始/最后序号，供上层审计。
- **Capture 顺序等待**：设备完成 300 ms 丢弃后才发送 `audio.capture.ready`，第一个二进制帧的序号为 0；在此之前发送的语音不会被采集，用户界面必须等到 `audio.capture.ready` 后才提示“请开始说话”。

### 4.1 设备端信号处理

1. `arecord -D plughw:CARD=aic3104,DEV=0 -t raw -f S16_LE -c 2 -r 48000`
2. 取右声道（channel index 1）；左声道为全 0，丢弃。
3. 丢弃前 300 ms 原始数据（启动瞬态）。
4. 95 阶 Hamming 窗 sinc 低通（截止约 10.8 kHz，12 kHz 以上衰减 > 50 dB）+ 2:1 抽取 → 24 kHz。
5. 每 20 ms（480 samples）打序号并作为 Binary Frame 发送。
6. 质量指针：输出 PCM 的 RMS/峰值/削波数，以及输出前 100 ms 的 RMS/峰值（用于验证瞬态未进入 PCM）。

### 4.2 播放

1. `aplay -D plughw:CARD=aic3104,DEV=0 -t raw -f S16_LE -c 1 -r 24000`（独占）。
2. `playback.start` 到达后打开 aplay（EBUSY 时最多重试 3 次，退避 200/500/1000 ms）。
3. 成功后回复 `audio.playback.started`；随后按序接收 Binary Frame 并写入 aplay stdin。
4. `playback.stop reason=finished`：排空已收帧、关闭 stdin、等待 aplay 自然退出，再回复 `audio.playback.finished`。
5. 其他 reason/错误：终止 aplay 并释放设备，回复 `audio.playback.finished`（`reason=error/...`）。
6. Function Calling 轮次中若一次模型响应包含普通语音 preamble 和工具调用，后端会先
   播放完 preamble（该 `playback` 流正常结束），执行安全技能后再发起后续响应；后续
   音频使用新的 `playback_stream_id`，不会复用已结束的流。

## 5. 前端 ↔ 后端消息（`/ws/ui`）

前端消息同样使用 §2 信封。当前前端只连接本机后端 `ws://<laptop>:8000/ws/ui`。

### 5.1 前端 → 后端

| `type` | `payload` | 说明 |
|---|---|---|
| `ui.hello` | `{client:"web-console", version:1}` | 连接后发送（可选） |
| `ptt.start` | `{}` 或 `{provider}` | 开始按下说话；没有会话时自动创建（默认 provider）；状态非 IDLE 时拒绝 |
| `ptt.stop` | `{}` | 松开/取消；后端在 PREPARING/RECORDING 时向设备发送 `capture.stop` |
| `session.start` | `{provider?}` | 显式创建会话 |
| `session.stop` | `{}` | 结束会话（中止当前轮、释放设备、关闭 Provider） |

### 5.2 后端 → 前端

| `type` | `payload`（关键字段） | 说明 |
|---|---|---|
| `ui.welcome` | `{server_time, protocol_version, heartbeat_interval_ms, device{...}, session{...}, providers[...], default_provider}` | 连接后第一帧；含完整快照与后端默认 Provider |
| `device.status` | `{online, device{online, device_id, name, info, connected_at, last_seen_ago_ms, status}}` | 设备上下线/心跳 |
| `session.started` | `{active, session_id, state:"IDLE", provider, simulated, ...}` | 会话创建 |
| `session.state` | `{active, session_id, state, provider, simulated, stream_id, error, turns_completed, last_turn}` | 状态变化；`state ∈ IDLE/PREPARING/RECORDING/PROCESSING/PLAYING` |
| `session.stopped` | 同上 + `reason` | 会话结束 |
| `audio.capture.ready` | `{stream_id, state:"RECORDING", discard_ms, ...}` | **网页此时才显示“请开始说话”** |
| `transcript.partial` / `transcript.final` | `{stream_id, text, simulated, provider}` | 仅真实 ASR Provider（Qwen）会发送；Mock 不发送 |
| `response.text.delta` | `{stream_id, delta, text, simulated, provider}` | 回答文本增量（`text` 为累计值） |
| `conversation.entry` | `ConversationEntry{id, role:"user|assistant|system", text, timestamp, provider, simulated, metadata}` | 对话记录；Mock 的 system 提示显式标注模拟 |
| `response.completed` | `{stream_id, text, simulated, provider, metrics{...}, entry}` | 本轮完成（含具体耗时/字节/质量指标） |
| `error` | `{code, message, ...}` | 可显示错误（不自动清空会话） |
| `system.notice` | `{message}` | 非错误提示（如采集取消） |

### 5.3 HTTP API

| 方法/路径 | 说明 |
|---|---|
| `GET /api/health` | 健康检查 + 设备/会话/Provider 状态（不含密钥） |
| `GET /api/device` | 设备快照 |
| `GET /api/providers` | Mock/Qwen 可用状态与阻塞原因 |
| `GET /api/session` | 当前会话快照（含对话、最近一轮指标） |
| `POST /api/session/start` | 创建会话；body `{"provider":"mock|qwen"}`；设备离线 409，Qwen 未配置 503 |
| `POST /api/session/stop` | 结束会话 |

Provider 选择约定：`ui.welcome.default_provider` 来自后端 `AI_PROVIDER`；Web Console 展示各 Provider 的 `available`/`reason`。若默认 Provider 不可用（例如 Qwen 未配置或离线），Web Console 会自动改用第一个可用 Provider（当前为 MockProvider）并显示降级提示，同时把 Mock 标为“模拟”；用户结束会话后可在 Provider 下拉框切换到 Mock。显示“离线 / BLOCKED”的 Provider 不会自动重试或伪装成真实回答。`/api/providers` 的 `details.endpoint_template` 只含 `<workspace>` 占位符，不回传真实 Workspace 或 API Key。

## 6. duck-echo 安全门禁（设备侧）

Audio Bridge 在每次 `capture.start` / `playback.start` 之前，向 `/run/duck-echo/control.sock` 发送**唯一的只读请求** `{"method":"status"}\n`（超时 1.5 s），解析 `status.listening` 与 `status.music`。

- 任一为 `true`，或设备无法连接/解析该 socket → 返回 `device.error{code:"DUCK_ECHO_BUSY", message:"..."}`，拒绝开始采集/播放。
- 设备**不会**调用 `set`、`microphone` 或任何改变 duck-echo 状态的方法。
- 设备不会启动、停止、重启 duck-echo / robotd / padd / mediad，也不修改它们的配置。
- 安全技能在动作前也读取同一只读 status；`listening=true`/`music=true`/不可读时拒绝
  头部动作和 quack，不调用 `set`。
- 本限制导致：用户若按下 R3 让 duck-echo 进入聆听，AI 录音/播放会被拒绝；需要在产品层约定关闭本地语音（M2 再设计显式 handoff）。

## 7. 状态机

设备：`IDLE → PREPARING → CAPTURING → IDLE`；`IDLE → PREPARING → PLAYING → IDLE`；任意异常/断连 → `IDLE`（`BUSY`/`ERROR` 仅用于上报和拒绝并发命令）。  
后端会话：`IDLE → PREPARING → RECORDING → PROCESSING → PLAYING → IDLE`（无音频的取消：`PREPARING → IDLE`）。

PTT 时序：

```text
Web      ptt.start                ptt.stop
           |                         |
Backend    |--capture.start--------> |
Device     |  (duck-echo 只读检查)   |
           |<--audio.capture.ready--|   (300 ms 丢弃完成后)
           |<== binary PCM ====     |   20 ms / 960 bytes / seq 0..N-1
           |<--audio.capture.stopped|
Backend    |  Provider.finish_input()
Provider   |<-- text / audio events -|
Backend    |--playback.start-------> |
Device     |<--audio.playback.started|
Backend    |== binary PCM ======>   |   24 kHz mono
Backend    |--playback.stop(finished)|
Device     |<--audio.playback.finished|
Backend    |  session.state = IDLE
```

## 8. 已知限制 / 后续

- 前端未加独立 Token（本机/可信局域网限定）；生产对外需增加认证（M2）。
- 未实现多设备；设备身份由 `device.hello.device_id` 标识，Token 是唯一共享密钥。
- 不支持音频加密（局域网页明文 `ws://`）；跨不可信网络应使用 `wss://` 反向代理/TLS 隧道（M2）。
- 不支持全双工/AEC/唤醒词；`capture` 与 `playback` 完全串行。
- 序列校验失败的恢复策略是中止当前轮（不静默拼接）；Provider 会话保留，可下一轮重试。
- `system` 角色对话条目用于显式标注 MockProvider 不进行 ASR。
- `look_at_person` 仅对当前摄像头画面中可见的人脸做几何朝向调整；看不到人、画面里
  没有人脸或转头后丢失人脸时如实返回失败。它不会识别身份、区分谁在说话或进行声源
  定位；这些能力需要额外的感知/硬件设计。
- 安全头部技能要求机器人已由既有手柄/Studio 站稳并启动策略；本项目不会自动替用户
  站立或上力。机器人未就绪时技能返回 `robot_not_ready`，由模型如实告知用户。
