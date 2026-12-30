# Microduck AI Companion — M1.1 Qwen Realtime 真实云端接入与验收报告

**版本**：V1.0  
**日期**：2026-12-18（Asia/Shanghai）  
**阶段目标**：完成 Qwen Realtime 真实云端接入，使 Microduck 能通过自身麦克风与模型进行中英文语音对话，并由自身扬声器播放回答。  
**总体结论**：**真实云端验收 BLOCKED（未完成）**。本地没有 `DASHSCOPE_API_KEY`、`QWEN_WORKSPACE_ID`、`QWEN_MODEL`，因此没有建立任何真实 Qwen WebSocket 会话，也没有执行真实 smoke、Microduck 20 轮中英文、真实美国网络或 60–120 分钟稳定性测试。M1.1 可做的离线代码适配已按官方 Qwen‑Audio‑Realtime 协议完成并通过单元/离线验证，但这些结果**不能替代真实云端验收**；M1-Core 未被重构且 2026-12-18 Mock 回归正常。

状态图例：

- **完成（离线）**：真实本地运行过的单元测试/离线 SDK 校验/代码核验，**不是**真实云端结果。
- **BLOCKED**：因必需前置条件（凭据、Workspace、模型）缺失而无法开始真实测试；未伪造任何云端响应。
- **NOT TESTED**：未执行测试。
- **PASS** 一词仅用于有对应实际运行记录、且测试对象确实是所述内容的项；真实云端项在本报告中不使用 PASS。

## 状态总览

| 项目 | 状态 | 摘要 |
|---|---|---|
| 本地凭据/Workspace 检查 | 完成 | 三者未配置；`AI_PROVIDER=mock`；配置检查输出导出，未打印任何密钥 |
| 官方协议/模型/地域/Endpoint 核验 | 完成 | Qwen‑Audio‑Realtime 3.1 flash/plus；仅北京/新加坡；拒绝 `us-east-1` |
| Provider 与 SDK 2.1.6 适配 | 完成（离线） | PTT `turn_detection=null`；输入 16 kHz PCM、输出 24 kHz PCM；握手等待 `session.created/updated`；24k→16k 抗混叠重采样 |
| 离线 SDK wire 校验 | 完成（离线） | SDK 协议识别为 `qwen_audio`；`session.update` 字段核验通过；不打开网络 |
| 24k→16k 重采样验证 | 完成（离线） | 1 s → 1.000 s；20 ms 帧 480→320 样本；8 kHz 约 -59.9 dB、11 kHz 约 -63.5 dB；测试输入不削波 |
| 后端/设备单元测试 | 完成（离线） | 后端 **30 passed**；设备 **10 tests OK**（设备代码未改）；Web 构建成功 |
| 第一阶段真实 Qwen smoke | **BLOCKED** | 配置检查退出码 2，`network_attempted: false`；未连接、无 session、无文本/音频 |
| 真实 Microduck + Qwen 闭环 | **BLOCKED** | 未执行任何真实 Qwen PTT；无 Qwen 文本/音频播放记录 |
| 中文/英文各 10 轮 | **BLOCKED / NOT TESTED** | 0/10 中文、0/10 英文；未产生任何真实模型回答 |
| 真实美国网络测试 | **NOT TESTED** | 未使用任何代理伪装；未测试北京/新加坡地域从真实美国网络的表现 |
| 60–120 分钟稳定性 | **NOT TESTED** | 未测试真实 Qwen 连接异常、API 超时、重连、长稳、Wi‑Fi 断开 |
| 网页模型离线与 Mock 降级 | 完成（离线） | 临时 `AI_PROVIDER=qwen` 后端页面检查通过：Qwen 离线、自动回退 Mock、Mock 标“模拟”、Qwen 选项禁用 |
| M1-Core Mock 回归 | 完成 | 2026-12-18 浏览器两轮 Mouse/Keyboard Mock PTT 成功；设备服务无异常/ALSA 释放；不是 Qwen 证据 |

证据目录：`docs/evidence/`（本报告引用的文件名见附录 A）。

---

## 1. 环境与版本

| 项目 | 实际值 |
|---|---|
| 笔记本 | Windows；工作目录 `E:\OneDrive\欣旺达\11.MICRODUCK\microduck-ai-companion` |
| 后端 Python | `backend/.venv` Python **3.12.10** |
| 后端依赖 | `dashscope **2.1.6**`、`fastapi 0.166.0`、`uvicorn 0.56.0`、`websockets 17.4`、`pydantic 2.14.4`、`python-dotenv 1.2.4` |
| 前端 | Node **v24.19.0**，pnpm **11.7.0**，React/TypeScript/Vite 构建成功 |
| 浏览器验收 | 本机 Chrome（Playwright 头less），页面 `http://127.0.0.1:8000/` |
| 笔记本网络 | 以太网 DHCP **192.168.1.107**（2026-12-17 为 `192.168.1.110`，已更新设备配置） |
| Microduck | `duck-0fb4` / `hostname=duck-0fb4`，IP **192.168.1.111**，Radxa ZERO 3，Armbian 26.2.1，Python **3.13.5** |
| 设备 Audio Bridge | `/home/radxa/microduck-ai-companion/device`，PID 158857（radxa 用户），`ws://192.168.1.107:8000/ws/device` 已连接 |
| 设备既有服务 | `duck-echo`、`mediad`、`padd`、`robotd`、`microduck-studio`、`tofd`、`configd` 全部 `active`、`NRestarts=0`；`duck-echo` `listening=false`；采集/播放 PCM 均为 `closed`（2026-12-18 11:13 复核） |
| 网络/防火墙 | 沿用既有 M1 规则，**M1.1 未修改 Windows 防火墙**；设备仍只外连笔记本 |
| 实网状态 | 后端 `device_online=true`；本地默认 Provider 为 `mock`；Qwen 未配置 |

设备侧代码路径、24 kHz mono S16_LE 传输、duck-echo 只读门禁和 M1-Core 服务约束未变；M1.1 仅在笔记本 Provider、配置、音频重采样、测试、文档和最小 Web 降级选择上改动。

---

## 2. Provider 实现核验

### 2.1 先检查的实际文件与官方资料

检查并保守沿用以下现有实现（未做与 M1.1 无关的重构）：

- `backend/app/providers/qwen_realtime.py`、`base.py`、`manager.py`
- `backend/app/config.py`、`.env.example`
- `docs/deployment.md`、`docs/M1_Implementation_Report.md`
- `shared/protocol.md`
- M1 实际运行的 `backend/.env`（只检查键是否存在，未输出值）和设备状态

核验依据的官方文档（2026-12-18 访问）：

- [Qwen-Audio-Realtime WebSocket access](https://help.aliyun.com/en/model-studio/audio-realtime-websocket-access)
- [Qwen-Audio-Realtime user guide](https://help.aliyun.com/en/model-studio/qwen-audio-realtime-user-guides)
- [Qwen-Audio-Realtime client events](https://help.aliyun.com/en/model-studio/fun-audiochat-client-events)
- [Qwen-Audio-Realtime server events](https://help.aliyun.com/en/model-studio/qwen-audio-realtime-server-events)

官方资料确认：模型族包含 `qwen-audio-3.1-realtime-flash/plus`；Workspace Endpoint 为
`wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model={model}`（北京）和
`wss://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/realtime?model={model}`（新加坡）；
输入 `pcm` 为 16 kHz/16-bit/mono，输出 `pcm` 为 24 kHz/16-bit/mono；PTT 模式设
`turn_detection=null`。官方访问页没有列出美国弗吉尼亚地域。文档同时列出 3.0 模型，但本阶段按任务书只开放 3.1 flash/plus。

### 2.2 发现的差距（已修复）

M1 的旧 Provider 面向 `qwen3.8-omni-*` / `qwen3.5-omni-*`，允许 6 个地域（含 `us-east-1`），通过 `input_audio_config`/`output_audio_config` 配 24 kHz，不等待 `session.created/session.updated`，也没有 24k→16k 输入重采样。它**不能**直接用于这次 Qwen‑Audio‑Realtime 验收。

M1.1 的改动（仅在允许范围内）：

1. 模型校验改为 `qwen-audio-3.1-realtime-flash` / `qwen-audio-3.1-realtime-plus`；默认配置示例推荐 flash。
2. 地域校验只允许 `cn-beijing` 与 `ap-southeast-1`；`us-east-1` 及其他地域被拒绝；Endpoint 只由 region + workspace 推导。`QWEN_WS_URL` 仍保留为显式调试覆盖，但正常使用留空且状态接口不会回显真实 Workspace/URL。
3. 最低 SDK 版本改为 `dashscope >= 2.1.6`；已验证 2.1.6 的 SDK 会为 `qwen-audio-*` 选择 `qwen_audio` 协议、生成 workspace 的北京/新加坡 URL，并支持 `input_audio_format`/`output_audio_format` 与 `clear_appended_audio`。
4. PTT：`enable_turn_detection=False`、`turn_detection=null`、`modalities=["text","audio"]`、`input_audio_format="pcm"`、`output_audio_format="pcm"`；可选 `voice`/`instructions`。
5. 握手：Provider 启动接收线程，等待 `session.created` → 发送 `session.update` → 等待 `session.updated` 才允许发送音频；超时/错误抛 `ProviderError`。事件映射仍输出统一 `transcript.*`、`response.text.delta`、`response.audio.chunk`、`response.completed`、`provider.error`。
6. 输入音频：`send_audio` 将 M1 设备 24 kHz PCM 在 Provider 内送入 191 阶 Hamming 窗 sinc 多相 FIR（截止 7.2 kHz、3:2 抽取）→ 16 kHz mono PCM16，再调用 SDK `append_audio`；输出 24 kHz PCM 原样交给设备播放。
7. 轮次隔离：`sequence_number == 0` 时重置本地重采样器；若上一轮在 `finish_input` 前中止，则调用 `input_audio_buffer.clear` 丢弃远端未提交缓冲，避免上一轮输入串入下一轮。
8. `response.done` 的 `failed`/`cancelled` 和输入转写 `failed` 映射为 Provider 错误；正常完成事件携带输入/输出格式与采样率元数据。
9. 状态/接口如实反映可用性：缺凭据、缺模型、非法地域或 SDK 版本不足均 `available=false` 并给原因，不发起网络；`details.real_session_tested=false`；`endpoint_template` 仅使用 `<workspace>` 占位符，不回传真实 Workspace 或 API Key。
10. 新增 `backend/app/providers/audio_resampler.py`；测试覆盖重采样、SDK wire、握手、事件映射与 Provider 状态。Web Console 增加会话 Provider 选择、模型离线显示与 Mock 降级（不改 M1-Core 的 PTT/ALSA/设备协议）。

未修改：`device/` 任何文件、M1-Core 会话/音频路由核心、`duck-echo`、`robotd`、`padd`、`mediad`、系统服务、舵机/运动控制、Windows 防火墙。

### 2.3 离线 SDK wire 核验（完成，非真实握手）

证据：`docs/evidence/m1_1-offline-sdk-wire.json`（使用 `offline-placeholder-key` 与 `offline-placeholder-workspace` 占位值；**没有网络请求**）。

实际运行得到的本地 SDK 构造会话结果：

- `dashscope_version`: `2.1.6`
- SDK 识别协议：`sdk_session_protocol = "qwen_audio"`
- 默认/构造 Endpoint（占位 workspace）：`wss://<workspace>.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model=qwen-audio-3.1-realtime-flash`
- `session.update` wire（与 Provider 发送选项一致）：

```json
{
  "type": "session.update",
  "session": {
    "modalities": ["text", "audio"],
    "voice": "longanqian_v3.1",
    "input_audio_format": "pcm",
    "output_audio_format": "pcm",
    "turn_detection": null,
    "input_audio_transcription": {},
    "instructions": "offline contract placeholder"
  }
}
```

这只证明“我们的选项 + 已安装的 2.1.6 SDK 能生成正确的官方格式事件”，**不证明**真实服务器已完成握手、认证或推理。

---

## 3. API 配置状态

### 3.1 实际状态（测试时）

| 变量 | 状态 | 说明 |
|---|---|---|
| `DASHSCOPE_API_KEY` | **未设置** | 本地 `.env` 中为空；进程环境也未设置；本报告不输出任何 Key |
| `QWEN_WORKSPACE_ID` | **未设置** | 同上；状态接口只返回 `workspace_configured: false` |
| `QWEN_MODEL` | **未设置** | `.env.example` 推荐 `qwen-audio-3.1-realtime-flash`，但实际 `.env` 未配置 |
| `QWEN_REGION` | 未在 `.env` 显式设置；有效默认 **`cn-beijing`** | 代码默认值改为北京；不得用 `us-east-1` |
| `AI_PROVIDER` | 本地为 **`mock`** | 默认工程测试 Provider；可配置为 `qwen` 或在 Web Console 按会话选择 |
| `dashscope` | **2.1.6** | 安装在 `backend/.venv`，未全局安装；最低要求 `>=2.1.6` |

实时后端 `/api/providers` 结果（证据 `docs/evidence/m1_1-live-config-status.json`）：

```text
qwen.available = false
qwen.reason = "DASHSCOPE_API_KEY is not set; QWEN_WORKSPACE_ID is not set; QWEN_MODEL is not set"
sdk_version = 2.1.6
region = cn-beijing
model = ""
endpoint_template = wss://<workspace>.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime
real_session_tested = false
```

`POST /api/session/start {"provider":"qwen"}` 实测返回 **HTTP 503**，detail 为相同缺失项（证据 `docs/evidence/m1_1-qwen-start-blocked.json`）。这是设计行为，不是网络故障。

### 3.2 安全处理

- Key 只在笔记本后端环境变量/本地 `.env` 中定义；没有写入前端、Microduck、日志、报告或证据。
- 时段内未要求用户把 API Key 发到聊天窗口；任何后续步骤也只要求在本机 `backend/.env` 配置。
- `.env` 与设备 token 文件 git-ignored；本报告未包含任何真实密钥；`scripts/check_no_secrets_leak.py` 扫描通过（token 未泄露到文档/测试/证据；脚本只输出长度与扫描结果）。
- 状态接口/文档只给出 `api_key_configured` 布尔值、`<workspace>` 占位 Endpoint 和模型/地域。

### 3.3 解除阻塞前的配置步骤（未在本机执行）

在笔记本 `backend/.env`（不要提交、不要贴到聊天）填入：

```dotenv
DASHSCOPE_API_KEY=<本机阿里云百炼对应地域 API Key>
QWEN_WORKSPACE_ID=<对应地域 Workspace ID>
QWEN_REGION=cn-beijing          # 或 ap-southeast-1；不得 us-east-1
QWEN_MODEL=qwen-audio-3.1-realtime-flash
AI_PROVIDER=qwen                # 或保持 mock 并在 Web Console 选择 Provider
# QWEN_VOICE=longanqian_v3.1
# QWEN_INSTRUCTIONS=你是一只友好的机器鸭，回答保持简短
# QWEN_WS_URL=                  # 正常留空
```

然后重启后端，按 §5 运行 smoke。**Key/Workspace 尚未由用户提供，因此没有第 4 步之后的真实结果。**

---

## 4. Region 与 Endpoint

| 官方地域 | 官方 Workspace Endpoint（`{model}` 由 `model` 查询参数指定） | 本机当前状态 |
|---|---|---|
| 中国（北京）`cn-beijing` | `wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model={model}` | 有效默认地域；未连接（缺凭据） |
| 新加坡 `ap-southeast-1` | `wss://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/realtime?model={model}` | 代码/测试支持；未连接 |
| 美国弗吉尼亚 `us-east-1` | 官方 Qwen-Audio-Realtime 页面未列出 | **拒绝**；Provider blockers 与 `build_ws_url` 明确报错 |

- 认证：`Authorization: Bearer {DASHSCOPE_API_KEY}`；SDK 在 `Client(api_key, workspace, region)` / `connect(model, workspace)` 中处理；Workspace 也通过 SDK 的 workspace 请求头传递。Key 不进入 reporter、URL 或日志。
- 当前 local region=北京；model 为空；没有任何真实 DNS/TLS/WebSocket 连接被发起（smoke `network_attempted: false`）。因此“真实 Endpoint 可达/认证成功”是 **NOT TESTED**。
- `QWEN_WS_URL` 仅保留显式覆盖入口；M1.1 不把 `QWEN_WS_URL` 作为主路径，正常配置不设置。状态字段 `endpoint_template` 使用 `<workspace>` 占位符，不暴露真实 Workspace。
- 官方页面：参见 §2.1 的 [WebSocket access](https://help.aliyun.com/en/model-studio/audio-realtime-websocket-access) 与 [user guide](https://help.aliyun.com/en/model-studio/qwen-audio-realtime-user-guides)。

---

## 5. Smoke Test 结果

### 5.1 结论：**BLOCKED**

测试脚本：`tests/integration/qwen_smoke_test.py`。实际执行命令（连接后端相同解释器即可）：

```powershell
backend\.venv\Scripts\python.exe tests\integration\qwen_smoke_test.py `
  --wav tests\integration\assets\qwen_smoke_zh.wav `
  --out docs\evidence\m1_1-qwen-smoke-blocked.json
```

实测退出码 `2`，输出（完整文件见 `docs/evidence/m1_1-qwen-smoke-blocked.json`）：

```json
{
  "checked_at": "2026-12-18T11:12:56+08:00",
  "status": "BLOCKED",
  "reason": "DASHSCOPE_API_KEY is not set; QWEN_WORKSPACE_ID is not set; QWEN_MODEL is not set",
  "region": "cn-beijing",
  "model": "",
  "workspace_configured": false,
  "api_key_configured": false,
  "endpoint_template": "wss://<workspace>.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime",
  "sdk_version": "2.1.6",
  "network_attempted": false,
  "note": "No Qwen network connection was attempted; the required local configuration is incomplete."
}
```

按任务书逐项状态：

| 步骤 | 状态 | 说明 |
|---|---|---|
| 检查配置 | 完成 | 确认缺 Key/Workspace/Model，未打印任何值 |
| 建立 WebSocket | **BLOCKED** | `network_attempted=false`；未发起连接 |
| 等待 `session.created` | **BLOCKED** | 未连接，无事件 |
| 发送 `session.update`（PTT `turn_detection=null`，16k 输入/24k 输出） | **BLOCKED** | SDK 离线 wire 校验通过，但无真实发送/`session.updated` |
| 上传新测试语音 | **NOT TESTED** | 测试资产已准备但未上传 |
| `input_audio_buffer.commit` / `response.create` | **NOT TESTED** | 未连接 |
| 接收真实文本事件 | **NOT TESTED** | 无响应 |
| 接收 `response.audio.delta` | **NOT TESTED** | 无响应 |
| 接收 `response.done` 与音频完整性 | **NOT TESTED** | 无响应 |
| Endpoint/Region/Model 握手耗时 | **NOT TESTED** | 无连接，无耗时数据 |
| 云端错误代码 | **未产生** | 没有任何云端请求，故无云端错误码 |

### 5.2 已完成的替代离线验证（不冒充 smoke）

- SDK 版本/协议/Endpoint/`session.update` wire：完成，见 §2.3（`m1_1-offline-sdk-wire.json`）。
- 24k→16k 重采样与防混叠/时长/削波：完成，见 §8（`m1_1-resampler-metrics.json`）。
- Provider 状态、事件映射、握手逻辑、重采样集成、SDK 协议、API welcome 的单元测试：后端 **30 passed**（`docs/evidence/m1_1-final-tests.txt`）。
- 上述均**不是**真实 Qwen smoke；本报告不将 smoke 标为 PASS。

### 5.3 测试语音资产

为满足“使用新录制/新生成的无敏感内容测试短句、不要用 M0 旧录音”，2026-12-18 用本机 SAPI 新生成（不是 M0 录音）：

| 文件 | 文本 | 格式 | 时长 |
|---|---|---|---|
| `tests/integration/assets/qwen_smoke_zh.wav` | 你好，请用一句话介绍你自己。 | 24 kHz mono S16_LE | 约 3.92 s |
| `tests/integration/assets/qwen_smoke_en.wav` | Hello, please introduce yourself in one short sentence. | 24 kHz mono S16_LE | 约 4.32 s |

这两个文件因 smoke BLOCKED **未被上传到任何云服务**。20 轮真实中英文语音测试尚未进行，不能拿这些合成 smoke 资产替代真实 Microduck 语音轮次。

---

## 6. 真实 Microduck 闭环测试

**状态：BLOCKED / NOT TESTED（真实 Qwen）**。

- 没有执行“网页 PTT → Microduck 麦克风 → Audio Bridge → WebSocket → Laptop Audio Router → Qwen → 返回真实文本/音频 → Microduck 扬声器”的完整真实模型链路。
- 没有真实 Qwen 文本，因此没有“用户输入、模型文字回答、音频播放结果”的 20 轮记录。
- 没有真实 Qwen 音频，因此本阶段未验证真实生成音频的播放完整性、断裂、失真或 AEC/回显表现。
- 设备端的 M1-Core 采集/播放链路未被修改；设备 Bridge 仍在线。2026-12-18 为 M1.1 UI 变更做了一次 Mock 两轮浏览器回归（不是 Qwen 测试）：
  - 证据 `docs/evidence/m1-web-e2e.json`（2026-12-18 11:13）：WebSocket 已连接、Microduck 在线、鼠标/键盘两轮均成功；采集约 1.16 s/1.14 s（58/57 帧），Mock 回答带“模拟”标记；`console_errors=[]`、`page_errors=[]`。
  - 证据 `docs/evidence/m1_1-device-state.txt`（2026-12-18 11:13 复核）：`pcm0c=closed`、`pcm0p=closed`、无残留 arecord/aplay；既有服务全部 active、`NRestarts=0`；`duck-echo listening=false`。
- **上述 Mock 两轮只证明 M1-Core 与新增 UI 选择没有回归，不作为真实 Qwen 语音闭环证据。**

---

## 7. 中英文测试结果

**状态：BLOCKED / NOT TESTED**。

| 测试 | 要求 | 实际 | 结果 |
|---|---|---|---|
| 中文语音 PTT | 10 轮 | 0 轮 | BLOCKED（缺凭据；未执行） |
| 英文语音 PTT | 10 轮 | 0 轮 | BLOCKED（缺凭据；未执行） |
| 每轮用户输入转写 | 记录 | 无 | 无真实 ASR 事件 |
| 模型文字回答 | 记录 | 无 | 无真实模型输出 |
| 音频播放结果 | 记录 | 无 | 无真实 Qwen 音频 |
| 首文本/首音频/整轮延迟 | 统计 | 无 | 未测量（无真实会话） |
| 人工模型理解质量检查 | 人工听检 | 无 | 未执行 |
| 网页字幕与实际模型输出一致性 | 检查 | 无 | 未执行（无真实 Qwen 输出） |

本报告不把 M1-Core 的 Mock 回答、合成 smoke 资产或历史 M1 20 轮 Mock 结果计入中文/英文 Qwen 轮次。

---

## 8. 音频格式与重采样验证

### 8.1 格式契约

| 方向 | 官方要求 | 本工程实现 | 真实云端验证 |
|---|---|---|---|
| 设备 → Provider | —（M1 固定） | 24 kHz / mono / S16_LE（M1 未变） | 设备侧 M1-Core 已实测；Qwen 会话未建立 |
| Provider → Qwen | `pcm`：16 kHz / 16-bit / mono | 191 阶 FIR + 3:2 抽取产出 16 kHz / mono / 16-bit；`input_audio_format="pcm"` | **BLOCKED**（wire 格式已离线校验，未真实发送） |
| Qwen → Provider | `pcm`：24 kHz / 16-bit / mono | `response.audio.delta` 的 Base64 PCM 按 24 kHz 解码；`output_audio_format="pcm"` | **BLOCKED**（无真实响应） |
| Provider → 设备 | — | Qwen 24 kHz PCM → Audio Router 序号帧 → 24 kHz 播放；不重采样 | **NOT TESTED**（真实 Qwen 音频未播放；M1 Mock 24 kHz 播放正常） |

`input_audio_format`/`output_audio_format` 的 `pcm` 采样率/位深/声道定义以官方 client events 页面和 SDK 2.1.6 离线 wire 输出为准（`input_audio_transcription: {}`、`turn_detection: null` 见 §2.3）。

### 8.2 重采样实测（本地纯标准库实现）

证据：`docs/evidence/m1_1-resampler-metrics.json`（2026-12-18 运行）；实现：`backend/app/providers/audio_resampler.py`。

| 指标 | 实测 |
|---|---|
| 算法 | 多相（polyphase）Hamming 窗 sinc FIR，3:2 抽取，`taps=191`，截止 `7200 Hz` |
| 20 ms 帧 | 480 个 24 kHz 样本（960 bytes）→ **640 bytes**（320 个 16 kHz 样本） |
| 1 s 时长一致性 | 24,000 输入样本（1.000 s）→ **16,000 输出样本（1.000 s）** |
| 处理速度 | 约 **0.064 s** 处理 1 s 音频（纯 Python，测试机） |
| 通带（稳态） | 1 kHz **-0.00 dB**；6 kHz **+0.01 dB**；7 kHz **-1.26 dB** |
| 抗混叠（稳态，输出 Nyquist 8 kHz 附近及更高） | 7.5 kHz **-27.54 dB**；8 kHz **-59.94 dB**；9 kHz **-60.22 dB**；11 kHz **-63.49 dB** |
| 高电平不削波 | 输入 1 kHz 幅度 30,000 → 输出峰值 29,794 / 最小 -29,744；int16 边界削波样本 **0** |
| 流式等价/状态重置 | 单测验证 960-byte 分块与整体输入逐字节一致；`reset()` 清空状态 |

说明：通带/阻带增益为 0.5 s 音调稳态中段 `20*log10(output RMS / input RMS)`，边界样本被排除以排除滤波器启动瞬态。真实 M1 设备音频在该 Provider 内会经过同一实现；但真实 Qwen 会话因凭据缺失未实际接收这些数据。

### 8.3 其他音频检查状态

- **重采样前后时长一致（离线）**：完成；1.000 s → 1.000 s，20 ms 帧不丢时长。
- **没有简单丢弃采样点**：完成；使用抗混叠 FIR，8 kHz 处约 -60 dB；`audio_resampler.py` 不含直接抽样路径。
- **设备输入质量（历史 M1 数据）**：M1-Core 设备采集质量指针为 0 削波、首 100 ms 峰值约 -25 dBFS（见 M1 报告与设备日志）；M1.1 未改动设备采集代码。
- **真实 Qwen 输出播放**：**NOT TESTED**。M1-Core 的设备播放路径已被 2026-12-18 Mock 回归验证，但无法证明真实 Qwen 输出的音频块大小、电平、突变、网络断流下的播放表现。
- **线上实际协商采样率/声道/位深**：**NOT TESTED**；`session.update` 的字段和重采样输出已离线验证，但没有真实 `session.updated`/音频往返。

---

## 9. 延迟统计

**状态：未测量（BLOCKED）。** 没有建立真实 Qwen 会话，也没有响应或音频可计时，故本阶段不给出任何 Qwen 延迟数字，以免用 Mock 的 M1 数据冒充。

未来真实测试需记录（`qwen_smoke_test.py` 已实现记录字段）：

| 字段 | 定义 | 当前值 |
|---|---|---|
| `connect_ms` | Provider 建立 WebSocket 握手耗时 | 未测量 |
| `start_session_ms` | `session.created` → `session.update` → `session.updated` 总耗时 | 未测量 |
| `finish_input_ms` | 发送 `commit` + `response.create` 的耗时 | 未测量 |
| `first_text_ms_from_response_create` | 从触发 response 到首条模型文本 | 未测量 |
| `first_audio_ms_from_response_create` | 从触发 response 到首块音频 | 未测量 |
| 整轮完成时间 | 从 PTT 停止/response 触发到音频播放完成 | 未测量 |
| 错误率、握手/网络错误码 | 真实请求统计 | 未测量（无请求，故无云端错误码） |

M1-Core 2026-12-17 的 Mock 时延（首文本 134–169 ms、首音频 211–261 ms 等）**属于 Mock，不是 Qwen**，不在此表中计算。

---

## 10. 美国网络测试

**状态：NOT TESTED。**

- 没有在真实美国网络环境测试北京或新加坡地域的 WebSocket 握手、会话建立、音频上传、首文本、首音频、完整播放。
- 没有使用系统代理的美国出口来伪装真实美国网络；M0 的代理出口探测结果也未被复用为本阶段结果。
- 本阶段实际完成的是本地局域网方面的 M1-Core/UI 回归与离线 SDK/重采样校验，不包含任何真实美国网络数据。
- 网络位置与模型地域是两个概念：模型地域只能是北京/新加坡；后续任务书要求的是从真实美国网络访问这两个地域并记录延迟/错误率。本报告未执行该测试，不给出地域选择结论。

---

## 11. 稳定性测试

**状态：真实 Qwen 稳定性 NOT TESTED。**

未执行：

- 60–120 分钟真实 Qwen 连续运行；
- 多轮中英文真实对话；
- 真实 Wi‑Fi 短时断开（本轮未做任何设备网络修改）；
- Qwen 连接异常、API 超时、真实重建会话；
- 真实 Qwen 音频播放的设备资源释放与长稳；
- 真实美国网络条件下的错误率/断线重连。

已做的本地稳定性/安全性检查（不能替代上述）：

- 单元测试：**后端 30 passed、设备 10 tests OK**；HTTP/WebSocket 测试使用 TestClient，未访问真实 Qwen。
- 2026-12-18 M1-Core Mock 浏览器回归两轮成功；设备服务全部 active、`NRestarts=0`，ALSA PCM `closed`，无残留 arecord/aplay（`docs/evidence/m1_1-device-state.txt`）。
- 旧 M1 的 20 轮 Mock 与后端重启/断连清理证据仍是有效历史记录，但不属于 M1.1 Qwen 测试。
- 本阶段没有重启/修改任何 Microduck 既有 Robot 服务；没有运动指令。

---

## 12. 失败记录

### 12.1 真实云端失败

**无。** 因为缺少 Key/Workspace/Model，未建立任何真实 Qwen 连接，未收到真实云端错误码/HTTP 状态/失败响应。以下“阻塞”是本地配置检查结果，不应当作云端服务失败：

- `docs/evidence/m1_1-qwen-smoke-blocked.json`：`status=BLOCKED`，`network_attempted=false`，退出码 2；原因 `DASHSCOPE_API_KEY is not set; QWEN_WORKSPACE_ID is not set; QWEN_MODEL is not set`。
- `docs/evidence/m1_1-qwen-start-blocked.json`：`POST /api/session/start {provider:"qwen"}` → **503**，同样缺失项。
- `/api/providers`：`qwen.available=false`，`real_session_tested=false`。

### 12.2 发现并修复的实现问题

| 问题 | 处理 |
|---|---|
| M1 旧 Qwen Provider 的模型族（`qwen3.8/3.5-omni-*`）、6 地域（含 `us-east-1`）、24 kHz 输入配置与新任务书/官方协议不符 | 按 Qwen‑Audio‑Realtime 3.1 + 北京/新加坡 + 16 kHz 输入重采样适配；添加 blockers 与 SDK wire 测试 |
| SDK 最小版本旧注释为 2.0.1；无法确认旧版支持 `qwen_audio` 协议及所需方法 | 已验证 2.1.6；requirements 最低版本改为 `dashscope>=2.1.6`，并在状态/文档中注明 |
| 新增测试曾因把“重采样输出 16 kHz”与“模型输出 24 kHz”共用一个常量而失败（2 个失败：状态输出采样率、音频元数据） | 拆分为独立的 Provider 输入/输出常量；重跑 **30 passed** |
| 缺少真实云端导致的 smoke 无结果 | 未伪造；脚本明确输出 BLOCKED/network_attempted=false；在报告中逐项标记 BLOCKED/NOT TESTED |
| 需要模型离线/切换 Mock 时的 UI 能力 | 增加默认 Provider 不可用时的 Mock 回退、明确“离线 / BLOCKED”状态、会话 Provider 选择器和降级提示；临时后端浏览器验证通过，但真实 Qwen 仍 BLOCKED |

### 12.3 其他核验

- 本地 30 个后端测试、10 个设备测试、Web 构建均真实执行通过；详见 `docs/evidence/m1_1-final-tests.txt`。
- 浏览器降级测试 `docs/evidence/m1_1-ui-qwen-fallback.json`：临时后端 `AI_PROVIDER=qwen`（无凭据）时，页面 `warning` 显示“默认 Provider QwenRealtime 离线/不可用，已回退到 MockProvider（模拟模式，不进行真实语音识别）”，选中 `mock`，Qwen 选项禁用；该测试不连接 Qwen，设备离线是临时测试实例未接设备所致，不是 M1-Core 回归。

---

## 13. 尚未验证的事项

1. 真实 Qwen WebSocket 建立、HTTP 401/403、`session.created`、`session.updated`（全部 **BLOCKED**）。
2. 真实 `qwen-audio-3.1-realtime-flash` 与 `plus` 的模型可用性、语音识别质量、回答质量、中文/英文自然度（人工听检）。
3. 北京与新加坡两个地域的真实端到端延迟、错误率，以及从真实美国网络对两者的对比（**NOT TESTED**）。
4. 真实 Qwen 音频在 Microduck 扬声器上的播放完整性、音频断裂、失真、ALSA 占用冲突（**NOT TESTED**）。
5. 真实输入/输出在云端协商的实际采样率/声道/位深（代码与 SDK 离线格式已校验；真实 session **BLOCKED**）。
6. 真实 10 轮中文 + 10 轮英文、20 轮连续 PTT、首文本/首音频/整轮延迟统计与错误率（**BLOCKED**）。
7. 真实 Qwen 失败路径：API 超时、连接中断、会话重建、response 失败/取消、错误展示（**NOT TESTED**）。
8. 60–120 分钟稳定性、Wi‑Fi 短断、长时间内存/温度/句柄趋势与既有机器人服务零异常复测（**NOT TESTED**；本阶段只有短时 Mock 回归与离线测试）。
9. 真实 Qwen 返回字幕与网页字幕一致性、真实用户语音转写与对话条目记录（**NOT TESTED**）。
10. Key 轮换、真实凭据不出现在日志文件中的运行期审计（设计上未打印 Key；实际凭据尚未提供）。
11. 触摸屏 PTT 真实硬件测试（M1 实现使用 Pointer Events；M1.1 未做触摸硬件验收）。
12. 跨不可信网络的安全部署（wss/UI 认证/TLS 等，M2 范围）。

---

## 14. CES 部署建议

以下建议以“先解除 BLOCKED，再评估地域/模型”为前提；在完成真实测试前，不应把 M1.1 视为已具备 CES 真实 AI 展示能力。

1. **先完成本地凭据配置与真实 smoke**：在笔记本 `backend/.env` 填入对应地域的 API Key/Workspace，设置 `QWEN_MODEL=qwen-audio-3.1-realtime-flash`，重启后端并运行 `qwen_smoke_test.py` 的中英文资产。**不要**把 Key 发到聊天、写进前端/设备/日志/报告。
2. **确认地域与模型控制台状态**：分别在北京 `cn-beijing` 与新加坡 `ap-southeast-1` 的百炼控制台确认 `qwen-audio-3.1-realtime-flash/plus` 已开通；不要使用 `us-east-1`；在真实美国网络条件下分别测试两地域的握手、音频上传、首文本/首音频/播放完成，再据延迟/稳定性选择 CES 地域。
3. **先跑第一阶段再跑终端**：阶段 1 smoke 通过后，再按任务书做真实 Microduck 10 轮中文 + 10 轮英文、20 轮连续、人工听检；每个会话记录输入/回答文本/音频字节与时长/首文本/首音频/总时延/错误码。M1-Core Mock 工程测试可并行保留。
4. **保留 Mock 降级与清晰标识**：CES 现场真实 Provider 不可用时，Web Console 应明确显示模型离线，并允许切到 MockProvider（模拟模式）；Mock 必须持续标“模拟”，不得伪装为真实 AI。当前已验证默认不可用时 UI 自动回退与提示；真实 Qwen 可用后应重新验证 UI 选择 Qwen 的路径。
5. **预留安全与网络冗余**：CES 现场使用独立可控网络（不要依赖公共门户 Wi‑Fi）；准备真实美国网络到北京/新加坡的连通性与证书/防火墙预检；建议给笔记本与 Microduck 配置 DHCP 固定租约或稳定主机名，避免 IP 变更导致设备重连地址失效；保持 `duck-echo` 待机或定义清晰的产品层互斥策略。
6. **稳定性验收**：真实 Qwen 接入后完成 60–120 分钟、Wi‑Fi 短断、Qwen 连接异常/API 超时/重建会话测试；记录错误率、温度、内存、ALSA 释放和既有 `robotd`/`duck-echo`/`mediad` 等服务是否保持 active、`NRestarts=0`。发生故障时只重启本项目后端/Bridge，绝不由本工程自动重启原有机器人服务。
7. **安全加固（CES 展示版前）**：不要把 `/ws/ui` 暴露公网；需要远程时使用受控 TLS/wss 和访问认证；对 `QWEN_WS_URL` 保持留空、只用官方 workspace Endpoint；定期轮换设备 Token 与 API Key；日志只保留“是否配置”而不输出任何 Key/Workspace。
8. **演示前检查清单**：确认设备在线、桥连接、`duck-echo` 待机、Qwen 可用状态为真、当前会话 Provider 正确、Mock 降级路径可用、设备温度/网络正常、真实 smoke 有最新证据、历史与现场记录不混淆（M1 Mock 结果不作为 M1.1 Qwen 结果）。  
9. **后续优化方向**（不阻塞本次验收）：真实 Qwen 延迟/音频质量对比 Flash vs Plus；会话异常自动提示与重新开始流程（2026-12-25 已补异常结束提示和僵尸会话清理，见 §15；自动重建会话与历史回放仍是后续项）；真实对话记忆/历史管理；AEC/全双工/唤醒词（需单独安全评审）；UI 认证/wss（M2）；设备端 Audio Bridge 的 systemd 用户服务化需用户批准，且不得改动既有机器人服务。

---

## 15. 2026-12-25 真机会话异常修复（补充）

现场现象：14:53、14:54 两轮 Qwen 应答正常后，Qwen 实时会话在空闲期间于
14:56:59 以 `Realtime business error` 结束；旧后端没有在空闲时清理该会话，
导致 15:07 再次按 PTT 时向已断开的 WebSocket 发送音频，先后出现
`WebSocketConnectionClosedException` 和 `RuntimeError`，界面显示
“操作错误 Provider 接收音频失败: RuntimeError”。

修复：

- `SessionManager._consume_provider()` 在 provider 事件流意外结束时关闭该
  UI 会话、清理当前回合、发送 `error` + `session.stopped`；空闲时收到
  `provider.error` 也会结束会话，不再留下僵尸会话。
- `QwenRealtimeProvider` 记录异常类型、错误 `code`、`status_code` 与
  `message`（对 API Key/Workspace 做脱敏，不写入凭据）。
- `_consume_provider()` 异常路径避免先发一次错误、再在清理时重复报错。

验证：

- 后端 **51 passed**（新增 Qwen 异常详情脱敏、空闲 provider 错误结束会话、
  静默断流结束会话 3 项测试），设备 **18 tests OK**。
  证据：`docs/evidence/safe-skills-backend-pytest.txt`、
  `docs/evidence/safe-skills-device-tests.txt`。
- 15:27 独立真实 provider smoke 重新成功：模型触发 `nod` 工具调用，会话
  `completed=true`；说明当时不是全局无额度。证据：
  `docs/evidence/qwen-provider-recovery-smoke-20261225.json`。
- 后端已重启；当前无活动会话、设备在线。旧日志未保存 14:56:59 的
  DashScope 具体错误 code/message，只有 request_id；新代码会在下次异常时
  保留可读且脱敏的错误详情。

---

## 附录 A：证据文件（`docs/evidence/`）

| 文件 | 内容 |
|---|---|
| `m1_1-qwen-smoke-blocked.json` | 第一阶段 smoke 实测：BLOCKED、exit 2、`network_attempted=false`、缺 Key/Workspace/Model |
| `m1_1-live-config-status.json` | 实时健康状态与 Provider 配置（无密钥；Qwen 不可用原因、SDK 版本、地域、masked Endpoint） |
| `m1_1-qwen-start-blocked.json` | `POST /api/session/start {"provider":"qwen"}` 实测 503 阻塞结果 |
| `m1_1-offline-sdk-wire.json` | 离线 SDK 2.1.6 契约：`qwen_audio` 协议、北京 Endpoint、PTT `session.update` wire（占位凭据，无网络） |
| `m1_1-resampler-metrics.json` | 24k→16k 重采样：帧/时长、通带、混叠、削波、处理耗时实测 |
| `m1_1-final-tests.txt` | 后端 30 passed、设备 10 tests OK、Web 构建输出 |
| `m1_1-ui-qwen-fallback.json` / `.png` | 临时 `AI_PROVIDER=qwen` 无凭据后端的 Web 降级检查：Qwen 离线、自动回退 Mock、Mock 标“模拟”、Qwen 选项禁用 |
| `m1_1-device-state.txt` | 2026-12-18 11:13 设备状态：服务 active/NRestarts=0、duck-echo 待机、ALSA closed、进程/温度/负载 |
| `m1-web-e2e.json` / `m1-web-01-online.png` / `m1-web-02-turn1-done.png` / `m1-web-03-turn2-keyboard.png` | 2026-12-18 M1-Core Mock 回归（**不是** Qwen 证据；截图含新 Provider 选择/离线显示） |

## 附录 B：解除阻塞的下一步（供本地操作，不要在聊天中发送 Key）

1. 在笔记本 `backend/.env` 本机填写 `DASHSCOPE_API_KEY`、`QWEN_WORKSPACE_ID`、`QWEN_MODEL`、`QWEN_REGION`（`cn-beijing` 或 `ap-southeast-1`），确认对应地域模型在控制台可用。
2. 重启后端；`/api/providers` 的 `qwen.available` 应为 `true`、`real_session_tested` 仍为 `false`（真实验证后由测试证据记录）。
3. 运行本报告 §5 的 smoke 命令，记录结果文件后再决定是否进入真实 Microduck 20 轮。若 smoke 失败，保持 BLOCKED 状态，使用 Mock 做工程测试，不伪造真实结果。
4. 真实闭环验收完成前，本报告结论保持：**M1.1 真实 Qwen 验收 BLOCKED**；M1.1 离线代码适配已完成且 M1-Core 回归通过。
