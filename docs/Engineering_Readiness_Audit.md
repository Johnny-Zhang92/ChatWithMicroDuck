# Microduck AI Companion — 工程现状审计报告（CES Deployment Readiness）

- 报告版本：V1.0
- 审计日期：2026-12-18 17:25（Asia/Shanghai）
- 审计类型：只读工程审计；未开发、未重构、未运行测试、未操作设备、未调用云端 API、未修改配置。
- 审计对象：`E:\OneDrive\欣旺达\11.MICRODUCK\microduck-ai-companion` 当前工作树及其已有文档、代码、测试与证据。
- 本次唯一新增文件：`docs/Engineering_Readiness_Audit.md`。

> 审计方法说明：报告中的 PASS/PARTIAL/NOT TESTED 均基于已有文件与日志；本次审计没有重新执行任何测试或实时探测设备/云端。Git 基线读取、环境版本、本机 IP 和防火墙规则为本次只读检查结果。未读取 `backend/.env` 的值，也未读取任何密钥或 Token。

## 5.1 执行摘要

### 当前版本和 Git 状态

- 分支：`feat/ces-neon-dashboard`；HEAD：`7aebbb7c72009043fee9ade6675c31898add69b9`；审计开始时工作区 clean。
- 最近提交：`7aebbb7 docs(web): add CES UI upgrade report`、`a6ee641 feat(web): rebuild console as CES neon dashboard`、`5ce50c9 chore: baseline before CES neon web console upgrade`。
- `main` 仍停在基线 `5ce50c9`；无 tag；本分支尚未合并。仓库历史从 2026-12-18 的 UI 基线开始，早期 M1/M1.1 变更都在基线提交中，细化追溯依赖文档和证据文件。

### 当前真实可用能力

- **M1-Core 的真实设备音频链路有直接证据**：真实 Microduck 麦克风采集、真实扬声器播放、WebSocket、M1 记录中存档的 20/20 Mock 连续轮次（0 错误）、ALSA 释放、后端重启后的 WebSocket 重连均有测试/日志支撑。注意这 20 轮是真实设备音频 + MockProvider，不是真实 Qwen。
- **Web Console 的可展示能力有直接证据**：新版 Chrome E2E `docs/evidence/ui-upgrade-e2e.json` 记录 32/32 检查为 true，覆盖页面、WebSocket、设备在线、Qwen 配置/会话状态、Qwen/Mock 切换、真实设备鼠标/Space PTT（Mock 回答）、真实播放、结束会话、断线/重连界面和 390 px 响应式。
- **Qwen 真实云端接入已发生过**：`docs/evidence/m1_1-qwen-smoke-zh.json`、`m1_1-qwen-smoke-en.json`、`m1_1-qwen-smoke-zh-linger.json` 记录北京 `qwen-audio-3.1-realtime-flash` 真实连接，观察到 `session.created`、`session.updated`、文本、音频和 `response.completed`。真实设备还完成过一轮 Qwen 播放（`m1_1-qwen-live-one.json`，24.16 s 播放），但该轮的题面没有成为模型回答的主题。
- **系统边界和降级能力明确**：MockProvider 不做 ASR、明确标记模拟；Qwen 不可用时 UI 有历史降级证据；设备 Bridge 只读查询 duck-echo，不调用运动控制。

### 当前最大风险

1. **真实 Qwen 多轮/英文/语义质量未形成验收证据**。单轮真实设备 Qwen 已能跑通音频播放，但唯一存档的 live-one 题面是“你好，请用一句话介绍你自己。”，真实回答却在讨论“吃掉了什么”；`user_transcript` 为 null。没有 10 中文 + 10 英文、没有持续稳定性、没有 Qwen 错误/重连证据。详见 R-01。
2. **Audio Bridge 和设备重启恢复依赖人工操作**。文档明确要求前台 SSH 运行、不创建 systemd 服务；`logs/backend-m1_1-live2.log` 显示 16:55、17:04、17:13 三次心跳超时，随后靠人工重启/恢复。设备/网络异常后没有自动拉起机制。详见 R-02、R-03。

### 阶段判断

- **可以进入 CES Deployment Readiness 阶段**：基础硬件音频、核心代码、可观测性、UI 和测试资产都足以支持部署准备。
- **不能直接进入最终演示冻结/交付**：真实 Qwen 多轮验收、现场网络/恢复性、文档一致性和测试证据刷新尚未完成；尤其是上述两个 P0 风险未消除。
- 下一阶段仍应以验证、故障恢复和现场 Runbook 为主，不应扩建功能或重做 UI。

### 下一步最优先工作

执行 **CES-01：使用当前构建，由测试人员站在设备旁，通过网页 PTT 完成真实 Qwen 10 轮中文 + 10 轮英文验收**。它是唯一能直接证明 CES 核心承诺（人能对着机器鸭说出可识别的问题，并得到相关回答）的步骤，也可能是后续代码修复方向的依据；不需要先开发新功能。

## 5.2 当前版本基线

### Git 与版本

| 项目 | 当前值 |
|---|---|
| 分支 | `feat/ces-neon-dashboard` |
| HEAD | `7aebbb7c72009043fee9ade6675c31898add69b9` |
| 工作区（审计开始时） | clean（无未提交修改、无暂存修改） |
| 最近提交 | `7aebbb7`、`a6ee641`、`5ce50c9`；`main` 在 `5ce50c9`；无 tag |
| 后端版本 | `APP_VERSION = 0.1.0`；协议 v1 |
| Web 版本 | `web/package.json` 版本 `0.1.0` |
| 设备 Bridge 版本 | 配置默认/证据显示 `0.1.0`（当前设备未在本次审计中探测） |

### 本机审计环境（只读检查）

| 项目 | 审计结果 |
|---|---|
| 操作系统 | Windows 11 家庭版中文版，版本 `10.0.26200` |
| Python | 本机和 `backend/.venv` 均为 3.12.10 |
| Node / pnpm | Node `v24.19.0` / pnpm `11.7.0` |
| 依赖管理 | 后端用 `backend/.venv` + requirements 文件；前端用 pnpm；设备端标准库 + 已有 PyYAML，无新 pip 依赖 |
| 当前笔记本 IPv4 | `192.168.1.107`，DHCP（`以太网 2`） |
| 防火墙（当前只读检查） | `Microduck-M1-Backend-8000` 启用，入站 Allow，TCP 8000，来源 `192.168.1.111`；`Microduck-M0-TCP-Temp` 也仍启用（TCP 18080–18081） |
| 本地配置 | `backend/.env` 存在且被 `.gitignore` 忽略；`device/config/config.yaml` 存在且被忽略；本次未读取其内容 |
| 设备型号/系统（来自历史证据） | Microduck（M0 报告记录为飞特 HD-1910 / Radxa ZERO 3W / RK3566），Armbian 26.2.1，Python 3.13.5；本次未重新探测 |
| 平台依赖 | 笔记本与设备同一局域网；Qwen 通过 WSS 出站到阿里云 Model Studio（北京/新加坡 workspace endpoint） |

### 当前运行状态与历史证据的边界

- 本次审计**没有访问设备、没有调用云端、没有查询本地 API**；因此“此刻设备是否在线、默认 Provider 是否仍为 Qwen”不能作为本次审计的 PASS 结论。
- 仓库内最新的可追溯运行证据是 2026-12-18 13:41 的 `docs/evidence/ui-upgrade-e2e.json`：Qwen 配置完整、真实 Qwen 会话可建立/结束，Mock PTT 两轮通过；它不证明之后几小时的状态。
- 本地后端日志 `logs/backend-m1_1-live2.log`（运行时日志，Git 忽略）显示 16:55:40、17:04:31、17:13:49 三次 `device heartbeat timeout`，以及 16:57:41、17:07:27、17:16:22 三次重新连接；日志最后记录的设备状态是 17:16:22 连接成功。该日志说明近期实际发生过多次设备离线，不属于正式测试，也不能证明当前状态。
- 本会话在 17:14 左右的运维检查还曾观察到设备 uptime 重置（约从 17:14:19 开始）以及随后人工重启 Audio Bridge。该检查不在本次只读审计中重复，未作为仓库测试证据；设备重启原因没有持久化日志，无法确认。
- 当前 `.env` 是否仍包含有效云端凭据、当前 `AI_PROVIDER` 值、当前设备 config 的 `server.url`，均未在本次审计中读取或探测；标记为 **NOT TESTED**。最新证据显示 Qwen 配置在 11:55–13:41 期间有效，且 UI 实际启动过真实 Qwen 会话。

## 5.3 当前架构图

以下 Mermaid 只包含当前仓库已存在的模块，不包含 AEC、唤醒词、运动控制、认证网关等未实现能力。

```mermaid
flowchart LR
  subgraph DEV["Microduck (Armbian / Python 3.13)"]
    MIC["AIC3104 microphone<br/>48 kHz · stereo S16_LE<br/>right channel signal"]
    CAP["audio_capture.py<br/>arecord · 300 ms discard<br/>20 ms frames"]
    PROC["audio_processor.py<br/>right channel + 95-tap FIR<br/>2:1 decimation"]
    BR["audio_bridge main.py<br/>state · heartbeat · reconnect"]
    PLAY["audio_playback.py<br/>aplay 24 kHz mono S16_LE"]
    SPK["AIC3104 speaker"]
    DE["duck-echo control.sock<br/>read-only status"]
    MIC --> CAP --> PROC --> BR
    BR --> PLAY --> SPK
    BR -.->|"status query"| DE
    PLAY -.->|"gate before open"| DE
  end

  subgraph LAP["Windows laptop (FastAPI / Uvicorn)"]
    DM["DeviceManager<br/>/ws/device · Bearer auth<br/>heartbeats · 15 s timeout"]
    SM["SessionManager<br/>PTT turns · state machine<br/>AudioRouter"]
    AR["AudioRouter<br/>sequence + frame limits"]
    PM["ProviderManager"]
    MOCK["MockProvider<br/>simulated · local WAV"]
    QWEN["QwenRealtimeProvider<br/>3/2 FIR 24k→16k input<br/>960 B output chunks"]
    UIB["UIBus<br/>/ws/ui broadcast"]
    API["HTTP API<br/>/api/health · /api/device<br/>/api/session · /api/providers"]
    WEB["React Web Console<br/>useCompanion"]
  end

  BR <-->|"WS /ws/device<br/>JSON control + binary PCM frames"| DM
  DM <--> SM
  SM --> AR
  SM --> PM
  PM --> MOCK
  PM --> QWEN
  SM <--> UIB
  UIB <-->|"WS /ws/ui"| WEB
  WEB -.->|"status/control checks (ops/tests)"| API
  API --> DM
  API --> SM
  QWEN <-->|"WSS Qwen-Audio-Realtime<br/>Beijing / Singapore only"| CLOUD["Alibaba Cloud Model Studio"]
```

### 模块职责与当前数据流

- **设备 Audio Bridge**：`device/audio_bridge/main.py` 是唯一入口；`audio_capture.py` 管理 `arecord`，`audio_processor.py` 做右声道/低通/2:1 抽取，`audio_playback.py` 管理 `aplay`，`ws_client.py` 是标准库 RFC6455 客户端，`config.py` 读取 YAML 且 token `repr=False`。设备不开放入站端口，只外连笔记本。
- **DeviceManager**：负责 `/ws/device` Bearer Token 鉴权、`device.hello`、心跳/15 s 超时、连接替换和二进制帧路由。设备每 5 s 发心跳，后端约每 10 s 发 `device.ping`。
- **SessionManager / AudioRouter**：负责会话/PTT/Playback 状态机、Provider 事件消费、序号与 20 ms/≤4096 B 帧校验、60 s 采集上限；Provider 事件到设备播放的队列和超时都集中在此。
- **ProviderManager**：注册 `mock` 与 `qwen`；`MockProvider` 使用本地固定 WAV，事件/文本均标 simulated，不发送 `transcript.*`；`QwenRealtimeProvider` 通过 `dashscope` 2.1.6 使用 workspace-scoped 北京/新加坡 WebSocket endpoint。
- **Web Console**：React 19 + TypeScript + Vite；`useCompanion` 持有 `/ws/ui` 状态与 PTT 操作；Web 界面通过 `/ws/ui` 接收实时状态，HTTP API 用于健康/会话/Provider 查询与测试。
- **外部依赖**：仅有阿里云 Model Studio（Qwen）和 Microduck 局域网；Mock 不依赖云端。设备侧没有额外 Python 包，UI 没有新增 UI/图标库。

## 5.4 功能完成度矩阵

| 模块/能力 | 代码/部署情况 | 验证证据 | 状态 | 当前缺口 |
|---|---|---|---|---|
| Microduck 真实麦克风与扬声器（M0 硬件验证） | 设备端已完成并经 M0 实测；AIC3104 经 `plughw` 使用 | `docs/M0_Validation_Report.md`、`docs/M0_evidence/`；M1 真实设备音频证据 | **PASS**（历史硬件验证） | 长时浸泡、真实 Wi-Fi 网络、人工听检等覆盖不足 |
| Audio Bridge（采集、300 ms 丢弃、右声道、48k→24k、20 ms 分帧、播放、ALSA 释放） | 已实现并部署；`device/audio_bridge/*` | `m1-20turns-summary.json`、`m1-device-audio_bridge.log`、`m1-device-final-state.txt`、设备 10 项单测 | **PARTIAL** | 正常路径 PASS；`DUCK_ECHO_BUSY` 拒绝路径、真实 Wi-Fi 断线、设备重启后的自动恢复未验证；无自启动 |
| 设备↔后端 WebSocket、Bearer 鉴权、心跳与重连 | 已实现；`device/audio_bridge/ws_client.py`、`backend/app/core/device_manager.py` | `m1-device-audio_bridge.log` 中后端断开后的重连与 ALSA 释放；后端鉴权/流程单测；`logs/backend-m1_1-live2.log` 的近期心跳超时 | **PARTIAL** | 后端重启/WS 断开路径 PASS；真实 Wi-Fi 黑洞/半开连接检测及设备重启恢复 NOT TESTED |
| FastAPI 后端与 REST/WebSocket API | 已实现；`backend/app/main.py`、`api/*`、`core/*` | M1 REST/WS 测试、M1 浏览器 E2E、新 UI E2E | **PASS**（已测试路径） | 最新的 31 项后端测试输出缺失；`/ws/ui` 无鉴权；Qwen 错误恢复未验证 |
| PTT 状态机、会话生命周期、AudioRouter | 已实现；`backend/app/core/session_manager.py`、`audio_router.py`、`web/src/hooks/useCompanion.ts` | 20 轮 Mock、Chrome 鼠标/Space、UI E2E、M1 重连证据 | **PARTIAL** | 正常路径 PASS；取消/失焦/页面隐藏的自动化覆盖不足；Provider 错误后不会自动重建会话；UI 断开不一定停止当前采集 |
| MockProvider | 已实现；固定 3.603 s WAV，明确 simulated，无 ASR | `m1-20turns-summary.json`（all_simulated=true，20/20）、`m1-web-e2e.json`、`ui-upgrade-e2e.json` | **PASS**（工程测试能力） | 只能验证链路和界面，不能证明真实语音识别/模型回答 |
| QwenRealtimeProvider（北京 flash） | 已实现；握手、16k 输入重采样、24k 输出 960 B 分块、事件映射 | 真实 API smoke（zh/en/linger）、`m1_1-qwen-live-one.json`、`ui-upgrade-e2e.json` 的 Qwen 会话建立/结束 | **PARTIAL** | 真实 API 握手/文本/音频已发生；设备端真实一话题面不匹配；10+10、多轮、错误/重连、稳定性、真实美国网络均未验证；部分证据早于当前 HEAD 的 960 B 修复 |
| Web Console（CES neon 版本） | 已实现并固定在 `feat/ces-neon-dashboard` | `ui-upgrade-e2e.json`（32/32）；`ui-regression/m1-web-e2e.json`；`docs/UI_Upgrade_Report.md` | **PASS**（已测试展示路径） | 真实 Qwen 语音轮未在 UI 中验收；取消/触摸未自动化；无独立前端单测；构建原始日志未归档 |
| 真实遥测/分析指标/错误展示 | 已实现；指标来自 assistant entry 的 `metrics`；无设备 RTT 时显示 “—” | `ui-upgrade-e2e.json`、`m1_1-qwen-live-one.json`、M1 20 轮指标 | **PARTIAL** | Mock 链路有真实数值；真实 Qwen 多轮遥测不足；设备 RTT 未暴露；Provider 错误路径未测 |
| 异常恢复（设备断连、后端重启、Provider 异常、UI 断连） | 设备断连/重启与 Provider 异常部分实现；无自动 Provider 重连；无 UI 断连停止当前轮 | M1 设备日志和报告、UI E2E offline/reconnect、后端日志近期超时记录 | **PARTIAL** | 真实 Wi-Fi/设备重启、Qwen 401/超时/限流、驱动空闲重连、Playback 长响应失败均未验证 |
| CES 部署与运维（自启动、脚本、网络固定、演示流程） | 只有部署文档和手工命令；无启动/停止/健康检查总脚本，无设备自启动；依赖人工 SSH | `docs/deployment.md`、`README.md`；本机当前防火墙/IP 检查 | **NOT TESTED / 未完成** | 需要搭建或批准自启动/守卫、固定 IP/便携路由器方案、Runbook/降级演练和最终冻结 |

> `AVAILABLE`/`available` 的代码语义：`QwenRealtimeProvider.status()` 中的 `available` 只由本地配置阻断项决定（API Key、Workspace、模型、地域、SDK 版本），不会探测云端；`details.real_session_tested` 仍硬编码为 `false`（`backend/app/providers/qwen_realtime.py:168-208`）。当前 UI 把 `available` 显示为“配置完整”，并只在真实活动会话时显示“会话已连接”；该区分在 `ui-upgrade-e2e.json` 中通过。

## 5.5 端到端链路审计

目标链路：

`Microduck 麦克风 → Audio Bridge → /ws/device → SessionManager/AudioRouter → QwenRealtimeProvider → 阿里云 Qwen → Provider 事件 → SessionManager → /ws/device → Audio Bridge → Microduck 扬声器`

### 5.5.1 设备采集与 DSP

- **采集入口**：`device/audio_bridge/main.py` 的 `DeviceBridge` 创建 `CaptureSession`；`device/audio_bridge/audio_capture.py` 打开 `arecord`（设备 `plughw:CARD=aic3104,DEV=0`，配置 48 kHz、2 声道、S16_LE），并独占该 PCM 设备。
- **启动瞬态**：`audio_capture.py:172-207` 按 `discard_ms` × 48 kHz × 2 声道 × 2 字节丢弃开头的 300 ms（57,600 字节）后才调用 `on_ready`；后端在收到 `audio.capture.ready` 前不会让 UI 提示“请开始说话”。这与 M0 发现约 250–300 ms 爆音一致。M1 报告记录此路径 PASS；本次未重新测得硬件爆音。
- **通道与 DSP**：`audio_processor.py:120-157` 只取右声道（channel index 1）；`:30-52` 设计 95 tap Hamming 窗 sinc 低通，`:68-117` 做 2:1 抽取，输出 24 kHz mono S16_LE。不是简单丢点。设备单测覆盖右声道、带内/混叠抑制、输出大小和质量指标（`device/tests/test_audio_processor.py`，10 tests OK）。
- **分帧与输出**：捕获线程按 20 ms = 960 字节 PCM 分块；`ws_client` 发送 `4-byte big-endian seq + PCM`。设备端 `config.py:121-128` 强制 48 kHz → 24 kHz、双声道右声道、20 ms、discard 0–1000 ms，防止配置漂移。
- **资源释放**：`audio_capture.py`、`audio_playback.py` 在停止/异常/断连时对子进程执行 terminate/kill 并回收；`main.py:159-187` 的 `_cleanup_connection()` 在 WebSocket 断开时停止 capture/playback；M1 日志证明 `arecord` 消失、`pcm0c/pcm0p` closed。
- **已覆盖风险/未覆盖风险**：真实 20 轮 Mock 与设备 10 项单测覆盖正常采集、ALSA 释放和 DSP；未覆盖真实 Wi-Fi 断线、真实设备重启后的自动恢复、`duck-echo` 处于 listening/music 时拒绝路径（M1 报告第 227 行将其列为 NOT TESTED，按设计拒绝；本次未触发）。M0 记录风扇底噪、近距离说话更佳；语音识别质量需现场人工确认。

### 5.5.2 设备→笔记本传输与 AudioRouter

- **格式**：24 kHz / 1 ch / S16_LE / 20 ms；传输帧 = 大端 uint32 sequence + PCM，20 ms = 960 B，同 `shared/protocol.md` 描述。
- **鉴权/心跳**：`DeviceManager._authorized()` 使用 constant-time 比较 Bearer Token；首包必须是 `device.hello`；15 s 无任何消息判定心跳超时；约 10 s 发送 `device.ping`；连接替换时旧连接被关闭（`backend/app/core/device_manager.py:99-171, 217-240`）。无入站设备端口。
- **后端校验**：`AudioRouter.accept_capture_frame()` 检查最小帧头、非空、16-bit 对齐、≤4096 B、序号连续、总采集时长 ≤60 s；序号错误/超限会中止本轮。`AudioRouter` 没有继续校验“必须正好 960 B”，960 B 约束由设备/Provider 侧共同保证。
- **背压**：设备发送通过带发送锁的同步 WebSocket；后端在设备读取循环中依次 `await` 处理。设备收包线程/服务器发送队列没有应用级队列上限；CaptureSession 的线程回调在发送失败时会结束捕获并触发错误。Server→device 二进制 playback 发送在事件循环中 await，Network backpressure 会自然传播。
- **测试与证据**：`backend/tests/test_audio_router.py`、`test_providers.py`、`test_session_flow.py` 中有帧校验/顺序/Provider 回调覆盖；M1 20 轮真实设备、M0 硬件验证和 `m1-device-audio_bridge.log` 证明正常路径。当前 HEAD 的 31 个测试定义没有一份 31 passed 的证据；最近存档为 30 passed（见 5.6）。

### 5.5.3 QwenRealtimeProvider 审计

- **配置与边界**：`backend/app/config.py:56-95` 从环境/本地 `.env` 读取 `DASHSCOPE_API_KEY`、`QWEN_WORKSPACE_ID`、`QWEN_REGION`、`QWEN_MODEL`；API Key/Workspace `repr=False`，`public_summary()` 只输出 `api_key_configured`/`workspace_configured` 布尔值；设备侧没有 Qwen 凭据字段。审计没有读取这些值。
- **地域/模型**：仅允许 `cn-beijing`、`ap-southeast-1` 和 `qwen-audio-3.1-realtime-flash/plus`；`us-east-1` 被拒绝。Endpoint 由 region + workspace 生成（UI/证据中均只使用 masked endpoint）。真实成功证据只覆盖北京 flash；新加坡和 Plus 未验证。
- **状态语义**：`QwenRealtimeProvider.status()` 的 `available` 只表示配置前置条件满足；`real_session_tested` 一直为 `false`，即使当前已有真实 smoke/live-one 成功记录。UI 用活动会话而非 `available` 显示“会话已连接”，因此前端展示不混淆，但后端字段语义和真实测试状态仍不一致。
- **握手与 SDK 路径**：`connect()` 创建 SDK `Client(api_key, workspace, region)`，`start_session()` 连接 SDK realtime session，等待 `session.created` → 发送 `session.update`（`enable_turn_detection=False`/PTT、`enable_input_audio_transcription=True`、输入 `pcm`、输出 `pcm`、`output_modalities=["text","audio"]`）→ 等待 `session.updated`，握手等待上限 10 s（`qwen_realtime.py:230-306`）。真实 smoke 证据明确观察到 created/updated；本次未发起新的云端会话。
- **输入链**：每帧 24 kHz mono S16 PCM 经 `audio_resampler.py` 的 191 tap 多相（3:2）Hamming 加窗 sinc FIR 到 16 kHz mono，20 ms 输入 480 样本 → 输出 320 样本/640 B；不以简单丢弃采样实现。序号 0 时重置重采样器并清理未提交的 remote input buffer，避免静音/残留轮次 bleed。`m1_1-resampler-metrics.json` 记录时长保持、帧数、阻带衰减、无削波；`test_audio_resampler.py` 覆盖输出长度、增益/混叠/裁剪及流式一致性。
- **输出链**：真实模型返回 24 kHz PCM16 mono；Provider 把 `response.audio.delta` 聚合为 20 ms/960 B 分块，尾块在 `response.completed` 前 flush，失败/取消时丢弃尾块（`PLAYBACK_CHUNK_BYTES = 960`，`qwen_realtime.py:69` 及对应 `_map_event`/尾块逻辑）。这解决了历史真实故障：`logs/backend-m1_1-live.log:44-45` 记录 12:02:33 `AudioFrameError`，导致设备播放失败；当前 HEAD 的新增测试 `test_qwen_audio_is_rechunked_to_960_bytes_and_tail_flushed_before_completion` 覆盖该行为。该测试在当前 31 项测试定义中，但最新存档 `m1_1-final-tests.txt` 只有 30 passed。
- **输入转写**：真实 smoke（zh/en/linger）的 event types 中没有 `conversation.item.input_audio_transcription.*`；live-one 的 `user_transcript` 为 null。Provider 已设置 `enable_input_audio_transcription=True`，但在这三个真实 session/model/参数组合中未观察到用户输入转写事件；原因未确认。
- **错误处理**：握手错误事件/接收线程异常会发出 `provider_error`；SessionManager 会发出 UI 错误并中止当前 turn（`session_manager.py:552-557`）。Provider 没有内置重连/会话重建；真实错误路径（401、403、超时、限流、断网、模型不可用）没有测试证据。`QwenRealtimeProvider.close()` 有清理，但错误后是否应该保持/重建会话尚待定义。
- **真实证据时序**：`m1_1-qwen-smoke-zh.json` 11:55、`-en.json` 11:56、`-linger.json` 11:59 记录 API smoke 成功；`logs/backend-m1_1-live.log` 12:02 记录 AudioFrameError；`m1_1-qwen-live-one.json` 12:04 记录真实设备单轮（capture 4.32 s、playback 24.16 s、first_text 194 ms、first_audio 818 ms、total 25,366 ms）。当前 31 项测试和当前 HEAD 的 Provider 组合没有一份重新执行的 smoke 记录。

### 5.5.4 笔记本→设备播放与资源

- **播放流程**：Provider 输出经 SessionManager 的 playback queue（`asyncio.Queue(maxsize=250)`，每个 20 ms 块；约 5 s 背压窗口），由 `_playback_sender` 构造 4 B seq + PCM 帧发送到 `/ws/device`；设备 `PlaybackSession` 用 `aplay -D plughw:CARD=aic3104,DEV=0 -t raw -f S16_LE -c 1 -r 24000` 播放，检查 seq，单帧 ≤4096 B、总播放流 ≤60 s（`audio_playback.py:17-19, 90-170`）。
- **超时**：SessionManager 在 provider `response.completed` 后最多等待 playback 30 s（`session_manager.py:542-550`）；`_playback_sender` 等待设备开始 5 s、设备 `playback.finished` 20 s（`session_manager.py:559-604`）。真实 live-one 播放 24.16 s 已通过，但如果 Qwen 给出更长音频（当前设备侧允许 60 s），30 s 等待可能使长回答失败；这一边界未测试。
- **资源释放**：设备 `_on_playback_finished`/`_cleanup_connection` 结束/中止 aplay；M1 日志和设备最终状态显示 `pcm0p=closed`；连续 20 轮 181 帧/3.603 s 完成且无错误。 
- **背压/积压**：`BaseProvider` 的事件队列无界（`backend/app/providers/base.py:30,39-51`），Qwen 接收线程可较快地把整段 response 事件排入事件循环；SessionManager 的 playback queue 有 250 块上限。正常 24 s 回答未观察到积压问题，但未做长回答/内存测试。 
- **错误**：设备播放错误经 `device.error` 或 playback failed 事件传给 SessionManager，导致本轮中止和 UI 错误；当前没有针对 `PLAYBACK_FRAME_ERROR`、长时欠载、设备断连播放的端到端测试证据（M1 有设备断连资源释放日志）。 

### 5.5.5 PTT 状态机与会话生命周期

- **前端发起条件**：`web/src/hooks/useCompanion.ts:218-238` 只在连接已打开、设备在线、会话状态 `IDLE` 时发送 `ptt.start`；`pressingRef` 防止同一按钮按住期间重复发起。按住后必须等待 `session.state` 进入 `RECORDING` 且收到 `audio.capture.ready` 才显示“请开始说话”；未等待过早说话的声音会被 300 ms 丢弃和准备阶段处理掉。
- **后端状态机**：`SessionManager` 使用 `IDLE → PREPARING → RECORDING → PROCESSING → PLAYING → IDLE`（异常时回到 `IDLE`）。`start_session` 在已有活动会话、设备离线、Provider 未知/不可用时分别返回冲突/503；`ptt_start` 在会话未开始时会自动创建会话；`handle_capture_ready` 只接受 `PREPARING`，`handle_device_binary` 只接受 `RECORDING`；`handle_capture_stopped` 对无音频轮次取消并回到 IDLE，对有音频轮次调用 `finish_input`。见 `backend/app/core/session_manager.py:196-330, 331-465`。
- **释放/取消路径**：`useCompanion.ts:240-260` 在 `ptt.stop`、窗口 `blur`、页面 `visibilitychange` 时停止按住；`VoiceInteractionHero.tsx:37-67, 132-138` 处理 pointerup、pointercancel、lostpointercapture、keydown/keyup、blur，并在 pointerdown 时把焦点移到按钮以支持鼠标操作后的 Space。正常鼠标和 Space 的两轮路径有 M1 和 UI E2E 证据；pointercancel、lostpointercapture、visibilitychange、触摸硬件没有自动化证据，但代码路径存在。
- **会话/Provider 切换**：`_start_session_locked` 当前只允许一个新会话，Provider 名称在会话创建时决定；活动期间 UI 禁用 Provider 选择，后端拒绝新会话。该语义与“只有新会话才应用 Provider 切换”一致。
- **结束与清理**：`stop_session` 会发送 capture/playback 停止（best-effort）、取消或清理当前 turn、关闭 Provider 会话并清空活动会话；设备 WebSocket 断开时 `on_device_disconnected` 中止当前 turn 并回收资源。M1 证据显示断开时 `capture stopped reason=error`、`arecord` 消失、`pcm0c/pcm0p` closed、后端恢复后重新连接；后端重启也会触发设备重连和采集清理。
- **Provider 异常**：`_handle_provider_event` 收到 `provider_error` 后发送 UI 错误并 `_abort_turn`，当前轮结束；`_consume_provider` 异常时也会中止当前轮。SessionManager 未实现自动关闭并重建 Provider 会话；真实云端断连后的行为、是否需要用户手动结束/重新开始会话尚未测试（见 R-04）。
- **UI 控制通道断开**：`web/src/hooks/useCompanion.ts:196-205` 在 `/ws/ui` 关闭时清除了本地按住状态，但无法发送停止命令；后端 `backend/app/main.py:158-161` 在 UI WebSocket 断开时只注销 UIBus，不会停止正在进行的采集。设备侧上限为 60 s（`AudioRouter`），所以麦克风会在最坏情况下继续采集到该上限，需要后续在 R-10 中评估是否增加 UI 断连保护。
- **状态一致性观察**：正常流程中所有 UI 状态都来自 `/ws/ui` 广播，未见前端伪造 PTT 状态；断线后 UI 清空按住标志，刷新后以后端 `session.state` 为准。实际状态字段和 Provider 会话状态的演示口径正确，但 Qwen 真实 PTT 的多轮 UI 验收尚未执行。

### 5.5.6 Web Console 状态一致性

- **真实连接状态**：WebSocket 连接状态由 `useCompanion` 的浏览器 WebSocket 事件驱动；`Microduck` 在线状态来自后端 `device.snapshot()`/设备事件；两者都不是静态文案。
- **Provider 状态语义**：`ProviderStatusCard.tsx:50-101` 将 `p.available` 显示为“配置完整/离线 BLOCKED”，并用 `session.active && liveProvider === p.name` 判定“会话已连接”；这正确区分了“配置可用”和“Qwen 当前活动会话”。后端 `available` 的配置语义仍可能误导直接调用 API 的消费者，已在代码审计中注明。
- **会话与提示**：用户可见状态由 `session.state` 驱动；仅在收到 `audio.capture.ready` 后显示说话提示；Mock 会话有显式“模拟模式”系统条目，不发送用户 `transcript.*`；没有真实用户转写时显示“语音输入已提交”占位，而不是伪造识别文本（`ConversationPanel.tsx:45-68`）。
- **指标与对话**：分析区和对话条目读取后端 `conversation.entry` 元数据中的 `metrics`/`stream_id`（真实到达的数据）；设备通信 RTT 没有来源时显示 “—”；没有在前端硬编码延迟/音频数值。
- **证据**：`docs/evidence/ui-upgrade-e2e.json`（32/32）验证了真实 Chrome 中的 Qwen 配置/真实会话启动与结束、Mock PTT 两轮、真实设备播放、会话停止后的不可用状态、断线/reconnect 界面和 390 px 布局；`docs/evidence/m1-web-e2e.json` 与 `ui-regression/m1-web-e2e.json` 验证旧 UI 的鼠标/Space 流程。
- **未被这部分证明的**：真实 Qwen 音频 PTT 的 UI 状态闭环（当前 E2E 的 PTT 使用 Mock）；真实输入转写；pointercancel/触摸；长回答时 UI 的中间状态；Qwen 错误后的 UI 恢复。 

### 5.5.7 设备安全与既有服务隔离

- **只读门禁**：`device/audio_bridge/main.py` 的 `query_duck_echo()` 只向 duck-echo control socket 发送 `{"method":"status"}`，不发送 `set` 或其他控制命令；启动采集/播放前若 `ok=false`、`listening=true` 或 `music=true`，返回 `DUCK_ECHO_BUSY` 并拒绝打开 ALSA。完整代码路径见 `device/audio_bridge/main.py`、`device/audio_bridge/audio_capture.py`、`audio_playback.py`。
- **不触碰机器人控制**：Bridge 代码只包含音频、WebSocket 和只读 duck-echo 状态逻辑；未发现调用 `robotd`、`padd`、`mediad` 的接口，未发现运动/舵机/配置命令。M1 报告记录全流程既有服务 `duck-echo/padd/mediad/robotd/microduck-studio/tofd/configd` 全部 active、`NRestarts=0`；这是历史验证，本次未重新探测。
- **ALSA 独占与释放**：设备同一时刻只允许一个 capture 或 playback 会话；正常结束、错误和 WS 断开会停止子进程并释放 `pcm0c/pcm0p`。M1 最终状态和设备日志显示 closed；该设备最终状态是 2026-12-17 22:24 的历史快照。
- **互斥边界**：如果用户在设备本地按 R3 启动 duck-echo，本地语音会占用/声明音频资源，按设计 AI PTT 会被拒绝（`DUCK_ECHO_BUSY`）；M1 报告明确将 listening/music 共存场景列为 NOT TESTED（按设计拒绝），没有 AI/duck-echo 自动 handoff。CES 现场应把“保持 duck-echo 待机”纳入 Runbook。
- **仍存在的风险**：Bridge 没有自启动；设备重启后需要人工 SSH 启动；设备断开本地 ALSA 的方式受既有服务影响；本次没有验证真实 Wi-Fi 断开和 duck-echo 抢占路径。

### 5.5.8 链路结论

- **已经得到证明**：从真实 Microduck 麦克风到真实扬声器的 PCM 采集/播放/DSP/WebSocket/PTT 链路在 Mock 模式下有 20/20 连续证据；从后端到北京 Qwen flash 的 API 握手、文本、音频返回已有真实 smoke 证据；在 12:04 的真实设备 Qwen 轮次中，模型音频确实经设备播放完成。
- **尚未得到证明**：真实设备旁用户说话被正确识别并得到相关回答。`m1_1-qwen-live-one.json` 的题面、回答和 `user_transcript=None` 是直接反证：该轮技术链路成功，但不等价于语音内容验收。`logs/backend-m1_1-live2.log:39-60` 另记录 12:20–12:21 的三次 Qwen 会话轮次，但没有保存题面、回答文本或 UI 证据，不能用来替代 10+10 验收。
- **UI 与真实 Qwen 语音的组合未在 UI E2E 中验证**：UI E2E 只启动/结束真实 Qwen 会话；其 PTT 两轮由 Mock 回答。真实 Qwen 语音轮目前只有协议层 harness（`qwen_voice_loop.py`）的一轮和未被完整记录的日志轮次。
- **当前总体链路判断：技术上连通，语义/多轮/可靠性未验收。** 这与“进入 CES Deployment Readiness 阶段”的目标一致；在这些缺口关闭前，不应宣称“真实 Qwen 语音对话已通过 CES 验收”。

## 5.6 测试证据矩阵

### 5.6.1 判读规则与环境缩写

本次没有执行新测试。表中 PASS 仅表示“已有证据支持该测试项”，不表示 PASS 结果已经针对当前 HEAD 重新运行。证据较旧、代码在证据之后变化、或只覆盖了局部路径时标为 PARTIAL。

| 缩写 | 含义 |
|---|---|
| ED | 真实 Microduck（AIC3104 麦克风/扬声器）与笔记本处于同一局域网 |
| MOCK | MockProvider，明确 simulated、无 ASR |
| QWEN-BJ | 阿里云 Model Studio 北京，`qwen-audio-3.1-realtime-flash` 真实云端 |
| CH | Windows 11 本机 Chrome（Playwright headless） |
| LOCAL | Windows 本机后端 venv / pytest |
| DEV | 设备端 Python unittest 或设备运行时 |
| OFF | 离线，不发起网络请求 |

### 5.6.2 硬件、链路、前后端与 UI

| 测试项 | 状态 | 证据（文件/测试名） | 时间 | 类型/环境 | 结果与备注 |
|---|---|---|---|---|---|
| M0 硬件/音频/局域网可行性 | **PASS** | `docs/M0_Validation_Report.md`、`docs/M0_evidence/` 下原始记录（AIC3104、PCM、arecord/aplay、duck-echo、可达性） | 2026-12-17 | 真实设备/本机，ED | M0 报告记录采集、播放、独占用、网络验证通过；Qwen 当时因无凭据未测。历史证据，本次未复测。 |
| M1 真实设备 20 轮 Mock PTT | **PASS** | `tests/integration/m1_ui_client_test.py`；`docs/evidence/m1-20turns-summary.json`；`docs/evidence/m1-ui-20turns.log` | 2026-12-17 | ED + MOCK，真实麦克风/扬声器 | 20/20 completed，errors=[]；摘要 `all_simulated=true`；每轮 capture 0.66–0.80 s，playback 3.603 s；不是 Qwen，也不是 ASR 验证。 |
| 设备 DSP/质量指标单元测试 | **PASS** | `device/tests/test_audio_processor.py`（10 tests）；`docs/evidence/m1_1-final-tests.txt`（Ran 10 tests OK） | 2026-12-18 11:12 | DEV，无硬件依赖（DSP） | 覆盖右声道、FIR/降采样、输出大小、混叠和削波等；本次未重跑。 |
| 后端单元测试（当前全部测试） | **PARTIAL** | `backend/tests/test_*.py`；最新存档 `docs/evidence/m1_1-final-tests.txt` | 2026-12-18 11:12 | LOCAL，pytest | 静态统计当前 HEAD 有 31 个 `def test_`；存档为 30 passed。新增的 960-B 输出分块/尾块测试没有 31-passed 存档；历史 `m1-final-tests.txt` 为 16 passed。 |
| 前端构建/TypeScript 检查 | **PARTIAL** | `docs/UI_Upgrade_Report.md`（构建通过记录）；`docs/evidence/ui-upgrade-e2e.json`（成功加载页面）；`web/package.json` | 2026-12-18 | CH / 本机 pnpm | UI 报告记录 `pnpm build` 通过且 E2E 加载了构建产物，但仓库没有保存原始 `pnpm build`/`tsc --noEmit` 输出；`web/package.json` 没有测试框架。 |
| M1 Chrome E2E（鼠标 + 键盘 PTT） | **PASS** | `tests/integration/web_e2e.py`；`docs/evidence/m1-web-e2e.json`；`docs/evidence/ui-regression/m1-web-e2e.json` | 2026-12-17（旧 UI）；2026-12-18 13:41（回归） | CH + ED + MOCK | 两轮 PTT、对话记录、无 console/page error；回归在 `--provider mock` 下通过。 |
| 新 UI 32 项 Chrome E2E | **PASS** | `tests/integration/web_ui_e2e.py`；`docs/evidence/ui-upgrade-e2e.json` | 2026-12-18 13:41 | CH + ED + MOCK + 真实 Qwen 会话启停 | 32/32 检查 true，failed=false；覆盖 Qwen 配置/真实会话启动与停止、Provider 切换、鼠标/Space PTT、真实设备播放、分析数据、离线/重连界面、移动宽度。PTT 两轮使用 Mock；Qwen 仅启停会话。 |
| 后端重启/WS 断开后的设备重连和 ALSA 释放 | **PASS** | `docs/evidence/m1-device-audio_bridge.log`（断开、清理、退避、重连记录）；M1 报告 §6/§7；`tests/integration/hold_ptt.py` | 2026-12-17 | ED，后端/WebSocket 断开路径 | 设备日志记录 `disconnected; local audio resources released`、重连；M1 报告记录 arecord 消失、pcm closed。是后端/WS 触发的恢复，不是真实 Wi-Fi 或设备重启测试。 |
| 旧 UI 在 Qwen 未配置时的降级回退 | **PASS（历史）** | `tests/integration/web_provider_fallback.py`；`docs/evidence/m1_1-ui-qwen-fallback.json` | 2026-12-18 11:13 | CH + 旧 UI，无 Qwen 凭据 | 当时 Qwen available=false，UI 显示离线并回退到 Mock；该环境已被后续真实 Qwen 配置取代，当前回退行为未重新执行。 |

### 5.6.3 Qwen、可靠性现场测试与未验证项

| 测试项 | 状态 | 证据（文件/测试名） | 时间 | 类型/环境 | 结果与缺口 |
|---|---|---|---|---|---|
| Qwen 离线 SDK wire / 重采样契约 | **PASS** | `tests/integration/qwen_offline_contract_check.py`、`scripts/measure_resampler.py`；`docs/evidence/m1_1-offline-sdk-wire.json`、`m1_1-resampler-metrics.json` | 2026-12-18 11:12 | OFF，无网络 | 离线校验 SDK 2.1.6 协议字段、北京 workspace endpoint、PTT session.update、24k→16k 重采样；没有网络连接。 |
| Qwen 真实 API smoke（zh/en/linger） | **PASS** | `tests/integration/qwen_smoke_test.py`；`docs/evidence/m1_1-qwen-smoke-zh.json`、`-en.json`、`-zh-linger.json` | 2026-12-18 11:55–11:59 | QWEN-BJ，API only（无设备） | 三个真实会话均 `COMPLETED`、network_attempted=true，观察到 session.created/updated、文本、音频、response.completed；无用户输入转写事件。证据生成于当前 HEAD 的 960-B 输出修复/新增测试之前，之后没有重新跑 smoke。 |
| Qwen 真实设备单轮（TTS/协议 harness） | **PARTIAL** | `tests/integration/qwen_voice_loop.py`；`docs/evidence/m1_1-qwen-live-one.json` | 2026-12-18 12:04 | ED + QWEN-BJ | capture 4.32 s、playback 24.16 s、first_text 194 ms、first_audio 818 ms、total 25,366 ms；题面“你好，请用一句话介绍你自己。”的回答未围绕该题面；`user_transcript=null`。技术链路成功，语义/识别验收失败或不可判定。 |
| Qwen 真实设备多轮：中文 10 + 英文 10 | **NOT TESTED** | 未找到对应证据文件；`docs/M1_1_Qwen_Realtime_Validation_Report.md:267-281` 仍为未完成状态；`logs/backend-m1_1-live2.log:39-60` 另有 12:20–12:21 三次无题面/回答存档的 Qwen 轮次 | — | ED + QWEN-BJ | 没有 20 轮、没有中英文分段、没有题面-回答对应记录、没有 UI 证据；那三次日志轮次不能作为验收。 |
| Qwen 真实语音经 Web Console PTT | **NOT TESTED** | `docs/evidence/ui-upgrade-e2e.json` 只有 Qwen 会话启动/停止；真实 Qwen 轮走 `qwen_voice_loop.py` | — | CH + ED + QWEN-BJ | UI 的两次 PTT 是 Mock 回答；真实 Qwen 语音轮在 Web Console 中的端到端状态未验收。 |
| Qwen 输入转写/用户 ASR | **PARTIAL / 未观察到** | `backend/app/providers/qwen_realtime.py:230-238` 设置 `enable_input_audio_transcription=True`；三个 smoke 的事件类型中没有 input transcription；`m1_1-qwen-live-one.json` 的 `user_transcript=null` | 2026-12-18 | QWEN-BJ | 配置已请求输入转写，但真实会话均未观察到用户转写事件；原因未知，UI 只能显示占位。没有独立失败测试，但不能称为已支持。 |
| Qwen 新加坡区域、Plus 模型 | **NOT TESTED** | 代码仅允许 `cn-beijing`/`ap-southeast-1` 及 flash/plus；所有成功证据均为北京 flash | — | QWEN | 没有新加坡或 Plus 的握手、回答、播放、延迟证据。 |
| Qwen 认证失败/超时/限流/模型不可用与恢复 | **NOT TESTED** | `QwenRealtimeProvider` 错误事件映射代码存在；没有对应真实证据或故障注入记录 | — | QWEN-BJ | 401/403、握手超时、云端断连、rate limit、Provider 重建均无测试结果；当前会话不会自动重建。 |
| Qwen 60–120 分钟连续稳定性 | **NOT TESTED** | `docs/M1_Implementation_Report.md:228` 列为 NOT TESTED；无新增长测日志 | — | ED + QWEN-BJ | 没有长时轮次、内存/句柄/温度趋势；无法判断是否有累积资源问题。 |
| 真实美国网络（CES 现场或等价线路） | **NOT TESTED** | `docs/M1_Implementation_Report.md:224`、`docs/M1_1_Qwen_Realtime_Validation_Report.md` | — | QWEN | 所有成功证据位于中国校园网/本机网络；笔记本代理出口不能替代真实美国现场。 |
| 真实 Wi-Fi 断开/重连 | **NOT TESTED** | `docs/M1_Implementation_Report.md:225`；`tests/integration/README.md:44-46` | — | ED | 只验证过后端/WebSocket 断开；未关闭/恢复真实 Wi-Fi。近期 `logs/backend-m1_1-live2.log` 有多次心跳超时（16:55、17:04、17:13）和重连；属于运行事件，不是受控测试。 |
| 设备重启后的自动恢复 | **NOT TESTED / 未实现** | `docs/deployment.md:104,126-141` 明确前台运行、无需/不建 systemd；无自启动脚本；`logs/backend-m1_1-live2.log:257-291` 记录近期多次 disconnect/reconnect | — | ED | 设备重启需要重新 SSH 启动 Audio Bridge；本会话 17:14 左右观察到设备重启后人工重启 Bridge 才恢复（不属于仓库测试证据）。本次没有做正式重启恢复试验。 |
| 触摸屏 PTT 与 duck-echo 占用时拒绝 | **NOT TESTED** | `docs/M1_Implementation_Report.md:226-227`；代码层 `VoiceInteractionHero.tsx` Pointer Events 和 `DUCK_ECHO_BUSY` 门禁存在 | — | ED / 真实触摸屏 | 鼠标/Space 已测，真实触摸屏未测；未实际切换 duck-echo listening/music 验证拒绝路径。 |
| 当前 HEAD 的测试/修复后 smoke 刷新 | **NOT TESTED** | 无 31-passed 存档、无 post-960 smoke 存档；`docs/UI_Upgrade_Report.md` 32/32 是 UI 会话 | — | LOCAL / QWEN-BJ | 最新测试输出和修复后 API smoke 均未归档；当前结论中的 30 passed 和 11:55 smoke 属于更早版本证据。 |

### 5.6.4 文档与证据不一致

| 位置 | 文档中的旧表述 | 当前代码/证据 | 影响 |
|---|---|---|---|
| `docs/M1_1_Qwen_Realtime_Validation_Report.md:6,19-31,249,261-281` | 真实云端整体 BLOCKED、无 API Key、30 passed、smoke/20 轮未执行 | 真实 smoke 成功（zh/en/linger，11:55–11:59）；真实设备单轮完成（12:04）；当前测试定义 31 个 | 最高优先级文档漂移；会掩盖已完成验证和未完成验收之间的真正边界 |
| `README.md:7,79,110,133,145,175` | Qwen BLOCKED、无凭据、未执行真实 smoke、30 个 pytest | 真实 smoke/会话证据存在；当前测试定义 31 个 | 对外/对操作者的状态判断错误 |
| `AGENTS.md:31-33,57,93-94` | M1.1 真实会话 BLOCKED、本地 .env 没有 Qwen 凭据 | 事实已有真实 Qwen 会话证据 | 后续代理/开发可能据此错误停止真实联调 |
| `docs/M1_Architecture.md:3,179,193` | M1.1 更新仍称真实云端 BLOCKED | 有真实 smoke 和设备单轮证据 | 架构基线说明过时 |
| `docs/M1_Implementation_Report.md:5-8,223-227,262-292` | M1.1 更新仍称无凭据/未验收；旧模型的 `us-east-1` 描述已被后续更新替代 | M1 历史记录本身可保留，但顶栏“当前 BLOCKED”与之后证据冲突 | 历史与当前边界不清 |
| `docs/deployment.md:146,160,173-175,210`, 及 §7 | 当前 Qwen BLOCKED、默认 mock、30 tests；真实语音阶段仍写为待执行 | 11:55–13:41 已配置并成功建立真实 Qwen 会话；当前测试 31 个 | 部署操作者可能按过期前提跳过真实 Qwen 验收 |
| `tests/integration/README.md:17-27` | 本地无 Qwen 凭据、未执行真实 Qwen 握手/回答/20 轮 | 真实 smoke 和单轮已完成（20 轮仍未完成） | 集成测试入口说明过时，容易误判测试状态 |
| `backend/app/providers/qwen_realtime.py:207`（代码状态） | `details.real_session_tested` 硬编码 `false` | 已有真实 smoke/单轮证据；UI 已用活动会话区分连接态 | 不会影响当前 UI 的实时连接展示，但 API/报告消费者可能误认为从未真实测试 |

> 文档漂移不改变实际代码能力，但会直接影响 CES 准备和后续代理操作。建议在 CES-09 中统一以本报告的事实、时间和证据路径为准；M0/M1 的历史报告可保留，前提是顶栏或历史说明明确其适用范围。

## 5.7 风险清单

优先级定义：P0 可能阻断 CES 核心演示或构成明显稳定性/安全问题；P1 影响演示质量、恢复性或验收证据；P2 为工程/安全/文档改进项。

### 安全与隐私静态检查摘要

- 静态代码检查未发现 API Key、Device Token 或密码被打印到日志、返回前端或发送到设备的路径：`Settings`、`DeviceConfig` 的敏感字段使用 `repr=False`；`public_summary()` 仅输出布尔值；`/api/providers` 不返回 key/workspace 值；Qwen 凭据字段不在设备配置 schema 中；设备日志只记录音频质量统计而不是 PCM 内容。
- `.gitignore` 覆盖 `.env`、`backend/.env`、`device/config/config.yaml`、`data/`、`logs/`、`web/dist/`、`web/node_modules/`、venv。`scripts/check_no_secrets_leak.py` 存在，但本次没有运行它，因为审计规则禁止读取 `.env` 等密钥内容；本次也没有读取任何密钥值。
- 默认不持久化用户音频；`AudioRouter` 的调试 PCM 写入由 `DEBUG_RECORD_AUDIO` 显式开启并有 24 小时清理逻辑。该默认值和控制逻辑已在代码中核对；当前本地 `.env` 的实际调试开关未读取，标记为 UNKNOWN。
- 残余安全问题：`/ws/ui` 无独立认证、局域网明文 `ws://`、无 UI 登录（在 `shared/protocol.md:13,119-121,199-201` 明示为 M1 限制）；`Microduck-M0-TCP-Temp` 临时规则仍在；如果 CES 网络不是隔离的可信局域网，这些风险会升级。无证据表明本次审计前后存在密钥泄露。

### R-01 [P0] 真实 Qwen 多轮、中英文和语义正确性未验收

- **证据**：真实 API smoke 成功（`m1_1-qwen-smoke-zh.json`、`-en.json`、`-linger.json`），但真实设备单轮 `m1_1-qwen-live-one.json` 的题面与回答不相关，`user_transcript=null`；没有 10 中文 + 10 英文、没有 20 轮连续记录；`ui-upgrade-e2e.json` 的 PTT 两轮使用的是 Mock，Qwen 只启停会话；`logs/backend-m1_1-live2.log:39-60` 的三次 Qwen 轮次没有题面/回答存档。
- **影响**：CES 核心演示可能只证明“技术连通”，不能证明“用户真实说话可被理解并得到相关回答”；若现场因噪声、距离或识别偏差失败，当前没有多轮数据可快速定位。
- **触发条件**：任何真实语音轮次，尤其是 CES 现场的英文、远场、噪声环境和连续多轮切换。
- **建议**：优先执行 CES-01（10 中文 + 10 英文人工验收）；记录可追溯的题面/回答/UI/音频路径和失败分类。此阶段不需要先改代码；只有验收暴露明确问题才建立修复任务。
- **需授权/现场验证**：需要测试人员在设备旁，使用真实云端并承担相应 API 调用；需要用户确认 20 轮验收窗口。

### R-02 [P0] Audio Bridge 无自启动/守护，设备重启后依赖人工 SSH 恢复

- **证据**：`docs/deployment.md:104,126-141` 明确“不需要/不要创建 systemd”、前台运行；仓库没有启动/停止/健康检查总脚本；`logs/backend-m1_1-live2.log:257-291` 记录 16:55、17:04、17:13 三次设备心跳超时及 17:16 的人工恢复后重连；本会话此前观察到设备重启和人工重启 Bridge（非本次审计验证）。
- **影响**：设备重启、掉电、Bridge 进程崩溃或 SSH 会话结束后，CES 现场需要有人登录设备重新启动；如果发生在演示窗口内，会造成长时间离线。此前已实际发生过多次短时离线。
- **触发条件**：设备重启/掉电、Bridge 崩溃、SSH 连接丢失、设备网络中断。
- **建议**：CES-03 评估用户级服务/看护；如用户不批准系统级改动，则 CES-04 必须提供一键启动/停止/健康检查和现场恢复 Runbook，并在 CES-06 做冷启动演练。修复不能修改既有服务。
- **需授权/现场验证**：任何 systemd、sudo、自启动或系统服务改动必须先获用户批准；设备重启演练需要用户同意。

### R-03 [P1] 半开 WebSocket 的设备端检测不够及时

- **证据**：`ws_client.py:103,158-167,248-282` 只有一个 1 s 的 I/O 超时；未设置 TCP keepalive 或应用层心跳应答超时；设备端 `_heartbeat_thread` 只发送并捕获发送异常（`main.py:254-274`）。服务端能在 15 s 后判定失联并关闭，但设备端在 TCP 连接未立即报错时可能继续认为连接“活着”；直到发送失败/内核超时才会清理和重连。
- **影响**：可能出现后端显示设备离线、设备仍显示已连接且控制消息无法送达的状态；现场需要人工终止 Bridge。它是已观察离线事件的可能解释之一，但本次没有做根因测试。
- **触发条件**：Wi-Fi 黑洞、路由器断开/切换、NAT 超时、设备休眠等使 TCP 不立即关闭的网络故障。
- **建议**：在 CES-06 中用真实 Wi-Fi 断/连验证；必要时增加客户端存活超时/强制重连/看护。代码修改必须在用户批准后进行，并重新跑真实设备清理/重连测试。
- **需授权/现场验证**：关闭/恢复设备 Wi-Fi 或修改网络属于环境变更，需要用户批准。

### R-04 [P1] Qwen Provider 错误后缺少自动恢复，错误路径未测试

- **证据**：`SessionManager` 收到 `provider_error` 或 Provider 接收异常时只中止当前 turn，不关闭并重建 Provider 会话（`session_manager.py:467-557`）；`QwenRealtimeProvider` 没有自动重连；没有 401/403、超时、限流、云端断开的真实测试记录。UI E2E 只覆盖 Qwen 会话启停。
- **影响**：现场云端网络抖动或限流时，当前会话可能进入“轮次失败、Provider 已不可用”的状态；用户需结束并重新开始会话。若后续 PTT 继续发往失效会话，会重复报错，直接打断演示。
- **触发条件**：云端连接中断、鉴权/配额/限流异常、握手或 session.update 超时、DNS/TLS 失败。
- **建议**：CES-08 先做受控故障验证，定义用户可见的恢复步骤（结束/重建会话或自动回收），并只在实际需要时加入自动重连/会话重建。不要在无证据时重构 Provider。
- **需授权/现场验证**：需要可用于测试的凭据/故障注入方式；任何云配置或代码变更需要用户批准。

### R-05 [P1] 现场网络依赖 DHCP 地址，配置与防火墙尚未固定

- **证据**：`docs/deployment.md:8-21` 记录笔记本 DHCP 从 `.110` 变为 `.107`，设备 `server.url` 需要手工更新，防火墙规则仅允许设备来源 `192.168.1.111`；本机本次只读检查显示当前 IP 为 `192.168.1.107`（DHCP），M1 防火墙规则来源为 `.111`；未发现固定租约/静态 IP 已配置的证据。
- **影响**：现场路由器、DHCP 租约变化或换网络会导致设备无法连接笔记本；修改需要 SSH/端口权限，不适合演示前临时处理。
- **触发条件**：DHCP 续租、路由器更换、笔记本/设备重启后地址变化、现场网络与实验室不同。
- **建议**：CES-05 使用独立便携路由器并固定笔记本/设备地址（DHCP reservation 或静态），或明确固定主机名；更新 firewall 规则和 `server.url` 的变更流程；把网络检查加入 CES-10 演示 preflight。
- **需授权/现场验证**：需要路由器管理权限和用户批准；本次审计未读取或修改设备 config。

### R-06 [P1] 当前面向操作的文档和测试证据明显过时

- **证据**：5.6.4 中的 `README.md`、`AGENTS.md`、`docs/M1_Architecture.md`、`docs/deployment.md`、`tests/integration/README.md` 和 `docs/M1_1_Qwen_Realtime_Validation_Report.md` 仍称 Qwen BLOCKED/无凭据；当前测试定义 31 个而最新存档 30 passed；960-B 输出修复后没有 smoke 存档；`real_session_tested` 仍为 false（`qwen_realtime.py:207`）。
- **影响**：操作者或后续代理可能误判系统不可用，跳过真实 Qwen 验收，或使用错误的测试计数/测试命令；审计/交付时对“已完成/未完成”的判断可能冲突。
- **触发条件**：任何人员按 README/AGENTS/deployment 操作或做发布判断。
- **建议**：CES-02 刷新测试/证据；CES-09 统一更新当前状态和文档，保留历史版本但要标注日期/适用范围。无需先改功能代码。
- **需授权/现场验证**：文档变更是后续任务，本次审计不修改；更新前需用户确认事实边界。

### R-07 [P1] 长回答与播放等待超时不一致

- **证据**：SessionManager 在 Provider `response.completed` 后最多等 30 s 播放完成（`session_manager.py:542-550`），而设备 `audio_playback.py` 允许每个播放流最长 60 s；真实 live-one 的播放为 24.16 s；没有更长的真实 Qwen 回答测试。Qwen 模型输出长度/语音时长无显式上限。
- **影响**：如果模型生成超过约 30 s 的音频，技术链路可能因后端等待超时而中断；CES 上若被问到开放性问题，回答长度超出预期时会出现演示失败。
- **触发条件**：较长回答、慢速播放或设备回压、长时稳定性测试中累积延迟。
- **建议**：CES-01 观察真实回答长度；CES-07 测试长回答；在 Qwen instructions/Runbook 中限制回答长度属于可选的现场措施；只有在证据显示超时问题后再调整超时/音频长度策略，不能直接放松保护而不做测试。
- **需授权/现场验证**：需要真实云端长回答场景；后续修改需要用户批准并回归播放/资源释放测试。

### R-08 [P2] 用户输入转写在所有真实 Qwen 证据中未出现

- **证据**：`qwen_realtime.py:230-238` 请求了 `enable_input_audio_transcription=True`；真实 smoke 的 event types 中没有输入转写事件；`m1_1-qwen-live-one.json` 的 `user_transcript=null`。UI 在缺少真实用户转写时显示“语音输入已提交”占位，没有伪造识别。
- **影响**：真实说话内容在 UI 中可能没有转写，用户体验和验收记录不完整；但不会伪造内容，也不影响回答音频本身。
- **触发条件**：当前模型/SDK/参数组合下的真实 PTT 会话。
- **建议**：先完成 CES-01，确保不因转写缺失而影响核心对话；将输入转写根因调查作为条件性任务 CES-12（需真实云端/模型验证），不要用虚假转写填补。
- **需授权/现场验证**：需要真实 Qwen API 会话；如涉及模型参数/账户配置变更，需要用户批准。

### R-09 [P2，条件性升级] `/ws/ui` 无认证且为明文 ws://

- **证据**：`backend/app/main.py:106-110` 直接接受 `/ws/ui`；`shared/protocol.md:13,199-201` 明确这是本机/可信局域网限制；Qwen/设备 token 不保护 UI；服务器绑定 `0.0.0.0:8000`，M1 防火墙按设备来源限制端口。部署文档建议使用独立便携路由器/可信局域网。
- **影响**：若 CES 现场使用不受控 Wi-Fi 或允许他人接入，任何能访问该端口的客户端都可以触发会话/PTT/停止。若按隔离局域网方案执行，风险受控。
- **触发条件**：使用公共/不可信网络、防火墙规则过宽、允许观众设备接入。
- **建议**：CES 期间使用独立路由器，关闭不必要网络接口/规则，按 CES-10 做 preflight；后续再考虑 TV/Token/反向代理，不作为当前演示的前置功能开发。
- **需授权/现场验证**：需要用户批准网络隔离方案；当前审计不修改防火墙/网络。

### R-10 [P2] 浏览器断线/刷新时不主动停止后端采集

- **证据**：`web/src/hooks/useCompanion.ts:196-205` 在 UI WebSocket 关闭时只清除本地按住状态；`backend/app/main.py:158-161` 在 UI 断开时只注销 UIBus，不会停止当前 turn。设备采集由后端 60 s 上限保护，不会无限进行。
- **影响**：用户按住 PTT 时刷新页面、崩溃或网络中断，设备麦克风可能继续采集到 60 s 上限，麦克风占用和意外录音体验不佳；系统不会因此丢失设备/服务。
- **触发条件**：按住期间刷新/关闭浏览器、UI 网络断开。
- **建议**：CES 前确认是否有可接受上限；在 CES-06 或专门故障测试中验证；若影响现场体验，再评估“UI 全部断开则停止当前 capture”的逻辑，并回归多客户端/正常操作。当前无需为此新增开发。
- **需授权/现场验证**：浏览器/UI 断连测试需要用户批准；Backend 改动需要后续明确授权。

### R-11 [P2] Provider 事件队列无界，未见长时/高负载测试

- **证据**：`BaseProvider` 事件队列无界（`backend/app/providers/base.py:30,39-51`）；SessionManager 的播放队列为 250 块；无长时间、长回答或高事件率下的内存/句柄趋势证据。
- **影响**：若模型在极短时间内返回大量事件，且消费者因播放/网络受阻，事件积压可能增长；当前证据中未见问题，但无法证明长时稳定。
- **触发条件**：长回答、流式事件高峰、播放端阻塞、长运行会话。
- **建议**：CES-07 观测事件队列/内存/温度；如出现积压再设计有界队列/背压，不应预先重构。
- **需授权/现场验证**：需要长时云端会话和资源监控；当前无需先改代码。

### R-12 [P2] M0 临时防火墙规则仍在启用

- **证据**：本次本机只读防火墙检查确认 `Microduck-M0-TCP-Temp` 仍启用（TCP 18080–18081，来源 `192.168.1.111`）；`docs/M0_Validation_Report.md:50-56` 记录它由用户保留自清理；`docs/deployment.md:100` 也记录按 M0 报告清理。
- **影响**：遗留临时规则带来不必要的端口暴露/审计噪声，虽然仅限 Private 配置且来源受限；不是 CES 核心演示的直接阻断项。
- **触发条件**：安全审查、规则清单清理或网络环境不受信任。
- **建议**：在用户同意后清理 M0 规则并保留 M1 规则；不属于本次审计动作。
- **需授权/现场验证**：防火墙修改必须由用户批准；本次未修改。

### R-13 [P2] duck-echo 与 AI PTT 无自动 handoff，R3 误触发会拒绝 AI

- **证据**：Bridge 只读查询 duck-echo 并在 listening/music/不可读时拒绝 capture/playback（代码门禁）；M1 报告第 227 行将实际 listening/music 场景列为 NOT TESTED（按设计拒绝）；M1 最终状态显示 duck-echo `listening=false`。设备无自动切换/共享方案。
- **影响**：现场若有人按 R3 或本地语音服务被激活，AI PTT 会返回 `DUCK_ECHO_BUSY`，需要恢复 duck-echo 待机后重试；对非工程人员是演示中断风险。
- **触发条件**：现场操作 R3、duck-echo 音乐/语音功能启动、control.sock 不可读。
- **建议**：Runbook 中写明“演示期间保持 duck-echo 待机”；CES-10 演练中检查；产品是否需要共存/handoff 属于后续需求，不应在当前为演示改动 Bridge 的只读约束。
- **需授权/现场验证**：切换 duck-echo 状态属于改动设备运行状态，须用户明确批准才可测试；本次未操作。

## 5.8 未完成事项清单

### 已实现但尚未被充分验证

- 真实 Qwen 多轮 PTT：10 中文 + 10 英文；真实设备旁的语义理解；中文/英文上下文切换。
- 真实 Qwen 语音经 Web Console 的完整 UI 闭环（目前 UI E2E 的 Qwen 只验证会话启停，PTT 用 Mock）。
- Qwen 北京 flash 在当前 HEAD 上（960-B 输出修复之后）的正式 smoke；最新 smoke 证据在修复前。
- Qwen 的 401/403、握手超时、限流、云端断开、模型不可用、会话重建；`provider_error` 之后的恢复行为。
- Qwen 输入转写事件；当前真实 smoke/live-one 均未观察到。
- Qwen 在新加坡区域和 `qwen-audio-3.1-realtime-plus` 模型上的可用性和性能。
- 真实美国现场网络或等价正式线路；60–120 分钟连续稳定性、内存/句柄/温度趋势。
- 真实 Wi-Fi 断开/恢复、设备重启恢复、duck-echo `listening=true`/`music=true` 的拒绝路径。
- 触摸屏真实 PTT；UI 的 pointercancel/lostpointercapture/visibilitychange 自动化测试。
- 当前 HEAD 的 31 项后端测试、设备 10 项测试和前端 `pnpm build` 的完整最新输出记录。

### 已验证但仍有覆盖边界

- M1-Core：真实设备音频 + MockProvider 20/20，ALSA 释放，后端重启/WS 断连后的 Windows 与设备端恢复；没有真实 Wi-Fi/设备重启证据。
- Qwen API smoke：真实连接、握手、文本/音频事件和响应完成；不代表模型理解与语音质量，也不代表多轮/长时稳定性。
- 新 UI：32/32 浏览器检查、真实设备播放、Qwen 会话建立/结束、断线/重连 UI；没有真实 Qwen 语音轮，也没有真实触摸测试。
- 安全隔离：设备侧无运动控制调用，duck-echo 只读门禁代码存在，既有服务在历史测试中 active/NRestarts=0；没有本次实时复测。

### 尚未实现的能力

- 设备端 Audio Bridge（以及笔记本后端）的自启动、看护、自动恢复和统一健康检查/启停脚本。
- 设备重启后无需人工 SSH 的恢复路径；一套可在 CES 现场直接执行的 Runbook/一页式 preflight 可能也尚不完整。
- `/ws/ui` 的认证/TLS、对外暴露保护；当前是可信局域网假设。
- UI 断开时对当前采集/会话的自动处理。
- 固定 IP/DHCP 租约的工程化配置；当前依赖人工更新设备 `server.url`/防火墙。
- Provider 错误后的自动会话重建；需要先定义故障行为，再决定是否实现。
- 输入转写缺失的根本原因判断及所需配置/协议修正（若产品需要用户转写）。

### 不纳入 CES V1.0 的功能（建议留待 M2 或后续）

- AEC、全双工、打断、唤醒词（当前为 PTT 半双工；M1 报告明确未实现）。
- 机器人运动/Function Calling、舵机/动作控制（本工程明确不包含，且受安全边界限制）。
- 多设备并发、相机/视觉、其他 AI Provider、本地大模型、Web Console 新视觉/交互重构。
- `/ws/ui` 的生产级登录/多租户/TLS 网关、多用户 UI、长期审计平台；除非 CES 现场网络方案要求，否则不应为演示临时扩建。
- 用户音频长期存储/录音回放（默认禁止，调试选项也不应作为 CES 必需能力）。

### 本次审计无法确认、需后续验证

- 当前设备是否在线、当前 Bridge 是否仍由 SSH 前台会话保持、当前实际 `.env`/设备 config 的内容以及当前默认 Provider；本次没有进行 SSH/API/云端探测。
- `backend/.env` 和 `device/config/config.yaml` 是否仍符合现场使用的地址/Token 配置；本次只确认文件存在、被忽略，没有读取内容。
- 最新 Chrome E2E 之后，是否有代码/配置/证据发生未记录变化。
- 是否存在未归档的 20 轮 Qwen 人工测试尝试；目前没有可用于验收的记录。

## 5.9 下一阶段建议

下一阶段的目标是 **CES Deployment Readiness**，不是新增产品功能。建议按以下顺序推进；每项尽量先验证，再由证据决定是否写代码。

1. **先做真实的 Qwen 中英文多轮验收（CES-01）**。在设备旁用网页 PTT 完成 10 轮中文 + 10 轮英文，保留题面、模型回答、用户转写（若有）、延迟、播放和错误记录；固定“简短回答”的 instruction，避免长回答把时长和超时问题混入首次验收。没有这一步，其他优化无法证明 CES 核心价值。
2. **刷新当前基线的测试证据（CES-02）**。重跑后端 31 项测试、设备 10 项测试、前端构建/typecheck（如可），并在当前 Provider 上重跑 Qwen zh/en smoke；统一保存原始输出。它解决“31 个测试但只有 30 passed 存档”和“修复后无 smoke”的证据断档。
3. **把设备/网络恢复路径变成可重复的操作（CES-03/CES-04/CES-06）**。先由用户决定是否允许新增用户级自启动/看护；如不允许，就补齐一键启动/停止/健康检查和现场 Runbook，并实测重启/断网后的恢复时间。任何系统服务改动都必须先批准，且不得触碰既有服务。
4. **固定 CES 现场网络（CES-05）**。使用独立便携路由器，给笔记本和设备使用固定租约/固定地址；验证 `server.url`、Windows 防火墙规则和设备侧连接。不要依赖 CES 公共 Wi-Fi。顺带清理遗留 M0 规则需用户批准。
5. **再做长时稳定性和错误恢复（CES-07/CES-08）**。在 CES-01 通过后安排 60–120 分钟持续轮次，观察服务、内存、温度和日志；用受控方式验证 Qwen 认证/超时/断连后的行为，明确“自动恢复”还是“结束并新建会话”，再决定是否需要 Provider 层修复。
6. **把输入转写作为条件性增强（CES-12）**。如果真实 10+10 已满足 CES 语音目标，用户输入转写缺失可先记录为已知限制；若产品要求显示用户 ASR，再调查 Provider 参数、模型/协议或 SDK 版本。不得用 Mock/伪造文字补齐。
7. **准备演示 Runbook 与降级演练（CES-10）**。演练内容至少包括：检查后端/设备/Bridge 在线、Qwen 配置和活动会话状态、duck-echo 待机、固定网络、PTT 话术、播放确认、结束/重启会话、切换到明确标记的 MockProvider，以及证据采集命令。
8. **最后冻结（CES-11）**。只有所有 P0 关闭、P1 有明确结论、现场演练通过后，才合并 UI 分支、打 tag、冻结版本；保留未完成的模型区域/长时间稳定性项作为最终 limitations。

### 明确不建议现在做的事

- 不要重做 UI、引入新视觉或改变现有视觉升级范围；当前 UI 的任务是在已验收路径上稳定演示。
- 不要在没有实测证据前加入全双工/AEC、唤醒词、机器人动作、多设备、视觉或其他 Provider。
- 不要为“看起来更稳”而放松播放/采集保护或改动 ALSA/存量服务；先做故障测试，再决定修复。
- 不要在未刷新测试证据前对外宣称“31 项测试通过”或“20 轮真实 Qwen 通过”。
- 不要让 Qwen 多轮测试依赖未经批准的第三方网络代理来冒充美国现场网络；如果需要美国线路，应在现场或正式授权线路上测。

## 5.10 下一阶段工程任务建议

以下 Backlog 按依赖关系排列。这里只给出计划和验收标准，不代表已经执行或已获授权。

| ID | 优先级 | 任务 | 依赖/前置 | 验收标准 | 需要用户参与/授权 |
|---|---|---|---|---|---|
| CES-01 | **P0** | **真实 Qwen 中文 10 轮 + 英文 10 轮人工 PTT 验收** | 后端已配置有效 Qwen 凭据；设备在线；Audio Bridge 已启动；duck-echo 待机；当前构建可用；测试人员在设备旁 | 通过网页真实说话完成 10 中文 + 10 英文（20/20）；回答与题面相关；麦克风/扬声器/播放完成；错误为 0；每轮保存题面、回答、时间、播放与转写状态；若无转写须明确标记；失败则分类并另立修复任务 | 是：测试人员现场说话；批准真实云端调用；安排验收窗口 |
| CES-02 | P1 | 当前 HEAD 的测试与修复后证据刷新 | 用户批准运行测试/调用 Qwen；当前 HEAD；本地 venv/依赖可用 | 记录后端 31 项测试通过（或明确失败）、设备 10 项测试通过、前端构建/TypeScript 检查结果、当前 Provider 的 Qwen zh/en smoke 结果；保存原始输出到 `docs/evidence/`；无新增代码，除非失败定位到明确缺陷 | 需批准测试运行和云端调用；若只在后端 smoke，无需人在设备旁 |
| CES-03 | **P0** | Audio Bridge 自启动/看护方案决定与实施（或批准的替代方案） | CES-02 基线；用户批准是否可新增用户级服务/看护；设备重启窗口 | 受控设备重启后无需人工 SSH 即可自动连接并恢复在线；预设时长内通过健康检查；既有服务 active/NRestarts=0；若用户不批准，则明确登记为风险并由 CES-04/06 用人工 Runbook 覆盖本项 | 是：批准系统服务/自启动方案；参与设备重启验证 |
| CES-04 | P1 | 现场启动/停止/健康检查脚本与 Runbook 补齐 | 明确允许新增仓库脚本和现场操作文件；不修改既有设备服务 | 一条明确的健康检查能报告后端、设备在线、Bridge、Qwen 配置/会话状态（不输出密钥）；启动/停止步骤可由非开发者按文档执行；preflight 清单含网络、duck-echo、ALSA 检查；已在测试窗口演练 | 需要审核 Runbook 与脚本；设备操作按安全边界执行 |
| CES-05 | P1 | CES 现场网络固定：独立路由器、DHCP 保留/固定地址、地址变更流程 | 路由器管理权限；用户批准设备 config/Windows 防火墙变更 | 独立便携路由器下笔记本/设备地址固定；重启路由器后 `server.url` 和防火墙仍匹配；设备在线；网络变化处理流程写入 Runbook；M0 遗留规则按批准清理 | 是：路由器管理、配置更新授权、可能的防火墙变更 |
| CES-06 | P1 | 恢复性与故障注入演练：真实 Wi-Fi 断/连、后端重启、设备重启 | CES-03/04/05；用户批准关闭/恢复 Wi-Fi 及重启设备；当前 Qwen 配置 | 卸载/恢复 Wi-Fi、重启后端、重启设备三种场景均按预期恢复或按 Runbook 恢复；记录检测/恢复时间；ALSA 释放、无残留 arecord/aplay；既有服务不受影响；设备/UI 状态最终一致 | 是：现场允许切换网络/重启设备；需用户监督 |
| CES-07 | P1 | 真实 Qwen 60–120 分钟稳定性与资源观测 | CES-01 通过；用户批准云端调用；设备/笔记本可连续运行 | 60–120 分钟多轮真实语音（或按约定的人工检查频率）；无未处理错误；记录会话/轮次/时延、内存、句柄、温度、服务状态；资源趋势可接受；结束后 ALSA closed、无残留进程；输出可归档 | 是：安排运行窗口；可能需要人员在设备旁确认回答；批准云端成本 |
| CES-08 | P1 | Qwen 认证失败/超时/限流/云端断开的恢复验证与决策 | 可隔离的测试凭据或可控网络故障；用户批准测试方式 | 记录各故障场景的用户可见行为、会话状态和对下一轮的影响；验证“结束并新建会话”恢复步骤；判断是否需要自动重建；只在实际证据要求时进入代码修复；不得伪造成功 | 是：批准云故障测试/临时凭据或网络故障注入；不得影响生产凭据 |
| CES-09 | P1 | 当前状态、文档和证据一致性修复 | CES-01/CES-02/CES-06 结果已出；用户确认事实边界 | `README.md`、`AGENTS.md`、`docs/M1_Architecture.md`、`docs/M1_1_Qwen_Realtime_Validation_Report.md`、`docs/deployment.md`、`tests/integration/README.md` 与当前证据一致；明确历史/当前；测试数量、真实 Qwen 状态、未完成项、模型/区域限制准确；`real_session_tested` 语义说明 | 需要文档评审确认；无需新功能开发 |
| CES-10 | P1 | CES 演示 Runbook 与降级演练 | CES-01/CES-02/06 通过；演示网络与构建冻结 | 完成全流程彩排：preflight（网络/IP/Bridge/duck-echo/Qwen/ALSA）→ 真实 Qwen 演示 → 结束/重启 → Mock 降级（明确标记）→ 证据保存；每一步有负责人和命令；失败时能按 Runbook 恢复 | 是：用户/演示人员参加彩排；批准降级策略 |
| CES-11 | P1 | 最终合并、冻结与发布说明 | 所有 P0 关闭；P1 有明确通过或接受为限制的结论；UI 分支评审通过 | `feat/ces-neon-dashboard` 合并到目标分支并打 tag；工作区 clean；最终证据归档；发布说明列出已知限制（未做区域、长测结论、转写状态等）；版本号/构建可复现 | 是：批准合并/tag/发布；技术负责人复核 |
| CES-12 | P2（条件性） | Qwen 用户输入转写缺失根因调查（仅在产品需要用户转写时） | CES-01 完成；确认该能力是 CES 必须或有明确用户体验收益；用户批准真实云端测试 | 明确缺失原因（模型/参数/SDK/账户能力/事件处理）；若只需配置则补充测试；若需代码修复则单独评审；在所有情况下 UI 不得伪造转写 | 是：批准云端/模型参数测试与可能的代码改动 |

### 推荐下一项任务

**推荐 CES-01：真实 Qwen 中文 10 轮 + 英文 10 轮人工 PTT 验收。**

原因：它是当前唯一没有被验证、却直接决定 CES 核心承诺的环节；已有证据只证明真实 Qwen API 能连通，以及设备能播放一次真实 Qwen 音频，但没有证明“真实用户对着设备说的话被正确理解并得到相关回答”。完成 CES-01 后：

- 如果 20/20 通过，可把这一项从 P0 风险中移除，并把后续工作聚焦在恢复性、网络固定和证据刷新；
- 如果出现失败，可以按题面、语言、失败阶段和日志分类，建立小而准确的修复任务，而不是盲目重构；
- 它不需要先引入新功能，符合下一阶段“部署准备、验证、修复”的边界；
- 它需要现场人员和真实云端调用，因此必须由用户确认时间与授权；在用户确认前不执行。

执行 CES-01 时，建议同时收集 R-07（回答时长/30 s 播放等待）、R-08（输入转写缺失）和 Qwen 真实 UI 路径的现场证据；但不要为了测试而改变现有 UI 或 Provider 行为。

---

### 审计输出状态

- 本次审计只新增了本报告文件；没有修改任何代码、配置、测试、防火墙或设备；没有执行测试、SSH、真实录音/播放、设备/云端请求。
- 请在阅读本报告后确认是否进入 CES Deployment Readiness 的下一项任务。本报告不自动启动任何任务，也不替代用户对云端、设备或系统服务操作的授权。
