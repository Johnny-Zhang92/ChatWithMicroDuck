# Microduck AI Companion — M1 实施与测试报告

**版本**：V1.0
**日期**：2026-12-17（Asia/Shanghai）
**范围**：M1‑Core（真实设备音频 + 局域网 + Web Console + MockProvider）完成；M1‑AI（Qwen Realtime）适配器完成但**真实云端联调 BLOCKED**。
**结论**：**M1‑Core 已实际跑通，可使用；M1‑AI 未验收（缺少 API Key / Workspace / 模型与地域确认，且未在真实美国网络验证）。**

> **M1.1 更新（2026-12-18）**：本报告是 2026-12-17 的 M1 历史记录。此后 Qwen 适配器已按官方 Qwen‑Audio‑Realtime 协议更新为 `qwen-audio-3.1-realtime-flash/plus`、仅北京/新加坡区域、输入 16 kHz（笔记本内 24k→16k 抗混叠重采样）/输出 24 kHz，并增加握手等待与 UI 降级选择；真实云端会话仍因本地没有 API Key/Workspace/模型而 **BLOCKED**。本报告 §7 中旧的 `qwen3.8-omni-*` / `us-east-1` / 24 kHz 输入配置描述已被 superseded，请以 [M1.1 验证报告](M1_1_Qwen_Realtime_Validation_Report.md) 为准。

---

## 1. 完成了什么

### 1.1 M1‑0 现状检查

- 工作区此前只有 M0 报告与调研资料，**没有既有 M1 工程**；已在 `microduck-ai-companion/` 新建完整工程。
- 检查了设备与笔记本环境：设备 `duck-0fb4`（Radxa ZERO 3 / RK3566 / Armbian 26.2.1 / Python 3.13.5，无 numpy/websockets/dashscope，已有 PyYAML）；笔记本 Python 3.12.10、Node 24.19、pnpm 11.7、已安装 Chrome；`duck-echo` 待机（`listening=false`），无音频设备占用。
- 未发现任务书技术路线与现有环境的冲突；唯一调整是：设备端 WebSocket 客户端采用**纯标准库实现**（设备没有 websockets 包，且按约束不安装新依赖）；Mock 测试音频用本机 TTS 生成为 24 kHz 单声道 WAV 资产。

### 1.2 M1‑A Audio Bridge（设备端）

- `device/audio_bridge/` 完整实现：ALSA 独占采集/播放、300 ms 启动瞬态丢弃、右声道提取、95 阶 FIR 低通 + 2:1 降采样（48→24 kHz）、20 ms/序号分帧、duck-echo **只读**门禁、PTT 状态机、心跳、WebSocket 断线清理与指数退避重连、音频质量指标。
- 设备上部署在 `/home/radxa/microduck-ai-companion/device`（用户目录；无 systemd、无 sudo、无既有服务改动）。
- 设备端单元测试 10 项通过；20 轮连续真实采集+播放通过；断连清理测试通过。

### 1.3 M1‑B FastAPI 后端

- `backend/app/`：FastAPI + Uvicorn；`/api/health`、`/api/device`、`/api/session`、`/api/session/start`、`/api/session/stop`、`/api/providers`、`/ws/device`、`/ws/ui`。
- Device Manager：Bearer Token 鉴权、`device.hello` 注册、心跳/15 s 超时、连接替换、自动重连状态、能力信息、命令发送。
- Session Manager：会话/轮次状态机、自动创建会话、PTT 控制、结束/取消、异常恢复、对话记录、时延/字节/质量指标、播放流水线。
- Audio Router：4 字节序号校验、20 ms 帧限制、60 s 上限、播放帧构造、可选调试录音（默认关闭）。
- Provider Manager：`MockProvider`（无 ASR、显式 simulated）+ `QwenRealtimeProvider`（SDK 适配，未配置时 BLOCKED）。
- 后端单元测试 16 项通过。

### 1.4 M1‑C Web Console

- `web/`：React 19 + TypeScript + Vite；构建后由 FastAPI 托管于 `http://<laptop>:8000/`。
- 设备状态区、PTT 语音交互区（鼠标/触摸按住、键盘空格/回车、失焦/页面隐藏自动释放）、对话区、调试信息。
- 只有收到设备 `audio.capture.ready` 后才显示“请开始说话”；Mock 模式所有回答带“模拟”标记，不展示伪造的用户语音识别。
- 真实 Chrome 测试：鼠标按住 + 空格键共两轮通过，无 console/page 错误；截图见 `docs/evidence/`。

### 1.5 M1‑D Provider 层

- 统一 `BaseProvider` 接口与统一事件；`MockProvider` 完整实现（固定模拟文本 + `backend/assets/mock_response.wav` 3.603 s / 24 kHz mono / 181 帧）。
- `QwenRealtimeProvider` 已实现 `connect/start_session/send_audio/finish_input/receive_events/close`、SDK 事件映射、阻塞原因检查与配置入口。`dashscope 2.1.6` 已安装于 `backend/.venv`。
- **M1‑AI 未验收**：真实 Qwen 会话、语音输入、模型回答、生成音频均未执行（BLOCKED，详见 §7）。

### 1.6 M1‑E 通信协议与安全

- `shared/protocol.md` 完成 v1 协议：JSON 信封、设备/后端消息、二进制帧（4 字节大端序号 + 20 ms PCM）、前端/后端 WebSocket、REST、状态机、duck-echo 门禁。
- 设备 Token 仅通过 `Authorization: Bearer` 请求头传输（不进入 URL/payload/日志）；`.env` 与设备 config 均为 git-ignored；接口不返回密钥。
- 独立 M1 防火墙规则 `Microduck-M1-Backend-8000`（TCP 8000，仅 192.168.1.111，Private）经用户授权添加；**未复用 M0 规则**；结束时提供删除脚本。

---

## 2. 新增/修改了哪些文件

> 所有文件均为新建；未修改 Microduck 系统镜像、固件、标定、`/opt/microduck` 源码、systemd 或 ALSA 配置。设备上仅新增 `/home/radxa/microduck-ai-companion/`（代码、配置、日志）。本机新增本地忽略文件 `backend/.env`、`device/config/config.yaml`、`backend/.venv/`、`web/node_modules/`、`logs/`。

### 2.1 设备端（`device/`）

| 文件 | 说明 |
|---|---|
| `audio_bridge/main.py` | WebSocket、消息、状态机、duck-echo 只读门禁、心跳/重连 |
| `audio_bridge/audio_capture.py` | arecord 会话、300 ms 丢弃、分帧、错误/清理、质量指针 |
| `audio_bridge/audio_playback.py` | aplay 会话、流式队列、序号校验、自然结束/中止 |
| `audio_bridge/audio_processor.py` | 右声道、FIR 低通、2:1 抽取、质量计 |
| `audio_bridge/ws_client.py` | 纯标准库 RFC6455 客户端（含 Authorization 头、掩码、ping/pong、分片） |
| `audio_bridge/device_state.py` | 状态/指标线程安全存储 |
| `audio_bridge/config.py` | YAML 配置加载/校验（token repr=False） |
| `tests/test_audio_processor.py` | 10 项 DSP/质量指标 unittest |
| `config.example.yaml`、`requirements.txt` | 配置模板与依赖说明（仅 PyYAML） |

### 2.2 后端（`backend/`）

`app/main.py`、`app/config.py`、`app/api/{health,device,session}.py`、`app/core/{device_manager,session_manager,audio_router,event_manager}.py`、
`app/providers/{base,mock_provider,qwen_realtime,manager}.py`、`app/models/{events,session}.py`、`assets/mock_response.wav`、
`tests/{test_audio_router,test_providers,test_session_flow,test_api}.py`、`requirements.txt`、`requirements-dev.txt`、`pytest.ini`。

### 2.3 前端（`web/`）

`package.json`、`vite.config.ts`、`tsconfig.json`、`index.html`、`src/main.tsx`、`src/App.tsx`、`src/styles.css`、`src/hooks/useCompanion.ts`、`src/types/protocol.ts`、`src/vite-env.d.ts`。

### 2.4 协议、脚本、文档、测试

- `shared/protocol.md`
- `scripts/`: `rotate_token.py`、`verify_token_match.py`、`fw_add_m1.ps1`、`fw_remove_m1.ps1`、`summarize_20turns.py`（及 M0 中相关辅助脚本保留在 `M0验证/`）
- `tests/integration/`: `m1_ui_client_test.py`、`web_e2e.py`、`hold_ptt.py`、`README.md`
- `docs/`: `M0_Validation_Report.md`（及 `M0_evidence/`）、`M1_Architecture.md`、`M1_Implementation_Report.md`、`deployment.md`、`evidence/*`
- `README.md`、`AGENTS.md`、`.env.example`、`.gitignore`

> 未修改 `E:\OneDrive\欣旺达\11.MICRODUCK\M0验证\` 原始证据；M0 报告副本在新工程 `docs/` 下。

---

## 3. 各模块如何工作

详细见 [M1_Architecture.md](M1_Architecture.md) 与 [协议](../shared/protocol.md)。要点：

1. **设备端独占音频**：任一时刻只有一个 arecord 或 aplay；每次打开前只读查询 duck-echo `status`，`listening=true`/`music=true`/不可读则拒绝（`DUCK_ECHO_BUSY`）。绝不调用 `set`。
2. **采集**：`arecord` 48 kHz/2ch → 丢弃 300 ms（57,600 bytes）→ 取右声道（channel 1）→ 95 阶 Hamming sinc 低通（12 kHz 及以上实测 -59.8 dB ~ -63.7 dB）+ 2:1 抽取 → 24 kHz mono S16_LE → 每 20 ms（960 bytes）加 4 字节大端序号 → Binary Frame。**`audio.capture.ready` 在 300 ms 丢弃之后才发送**。
3. **播放**：`playback.start` → duck-echo 只读检查 → `aplay`（24 kHz mono）→ 接收 Binary Frame 写入 stdin → `playback.stop(finished)` 时排空并等待自然退出；其他原因/错误立即终止并释放。
4. **后端会话**：`ptt.start`（无会话时自动创建）→ 后端发 `capture.start` → 设备 `capture.ready` → 状态 `RECORDING`（网页此刻才提示说话）→ 收到 PCM 帧并逐帧 `Provider.send_audio` → `ptt.stop`/设备 `capture.stopped` → `Provider.finish_input` → `PROCESSING` → 首个音频块 → `PLAYING`（`playback.start` + 有序 Binary Frame）→ `playback.finished` + `response.completed` → `IDLE`。
5. **MockProvider**：不做 ASR；收到音频只计字节/帧/秒；返回带 `【模拟回答】…未进行真实语音识别` 的文本；播放固定 24 kHz 预置音频；不发送 `transcript.*`，UI 以 system 条目明确标注。
6. **QwenRealtimeProvider**：配置齐全时用 `dashscope.Client(api_key, workspace, region)` 与 `client.audio.realtime.connect(model=...)` 建立实时会话，手动模式（关闭 VAD，`append_audio`/`commit`/`create_response`），事件映射到统一事件；缺任一条件直接抛 `ProviderUnavailable`，不发起网络请求。
7. **Web Console**：`useCompanion` WebSocket 客户端（自动重连）归约状态；PTT 指针/键盘按住，松开/取消/失焦/隐藏停止；`captureReady` 驱动提示文案；对话区区分 user/assistant/system 与 simulated；调试区展示时延/字节/质量。
8. **安全**：Token 鉴权/不落日志、设备只外连、独立 M1 防火墙规则、默认不保存录音（调试开关 + 过期清理）。

---

## 4. 测试结果

所有 PASS 均有实际运行证据；BLOCKED/NOT TESTED 不标 PASS。

### 4.1 自动化单元测试

| 套件 | 命令（工作目录） | 结果 |
|---|---|---|
| 后端 pytest | `cd backend; .\.venv\Scripts\python.exe -m pytest -q` | **16 passed**（含协议/音频路由/Provider/会话状态流/HTTP+设备 WS 鉴权） |
| 设备 unittest（设备上实际运行） | `ssh … "cd /home/radxa/microduck-ai-companion/device && python3 -m unittest discover -s tests"` | **10 tests OK**（右声道、FIR 频响、混叠抑制、流式等价、质量计、削波计数等） |
| 设备 unittest（本机） | `cd device; python -m unittest discover -s tests` | **10 tests OK** |

### 4.2 真实设备 20 轮连续 PTT（M1‑A/M1‑B/M1‑D）

命令：`python tests/integration/m1_ui_client_test.py --turns 20 --hold 0.8`
证据：`docs/evidence/m1-ui-20turns.log`（原始）、`docs/evidence/m1-20turns-summary.json`。

| 指标 | 结果 |
|---|---|
| 完成轮次 | **20/20**，`errors: []` |
| 失败/断连/序号错误 | 0 |
| 采集 ready（从 ptt.start 到 capture.ready） | 平均 410.7 ms，398.8–448.2 ms（含 300 ms 丢弃） |
| 每轮采集时长 | 平均 0.77 s，0.66–0.80 s（33–40 帧 @20 ms） |
| 每轮播放 | 固定 3.603 s / 181 帧（Mock 资产）；20 轮全部自然结束 |
| 首个文本延迟（相对 capture.stopped） | 平均 152.3 ms，134–169 ms |
| 首个音频延迟 | 平均 241.2 ms，211–261 ms |
| 整轮耗时 | 平均 4131 ms，4098–4201 ms（大部分为 3.6 s 固定音频） |
| 每轮 ALSA | 采集/播放结束后 `pcm0c/pcm0p` 均为 `closed`；无残留 arecord/aplay |

### 4.3 真实 Chrome Web Console（M1‑C）

命令：`python tests/integration/web_e2e.py --hold 0.8`（Playwright + 本机 Chrome，无头）
证据：`docs/evidence/m1-web-e2e.json`、`m1-web-01-online.png`、`m1-web-02-turn1-done.png`、`m1-web-03-turn2-keyboard.png`。

| 测试 | 结果 |
|---|---|
| 页面连接/设备在线 | `WebSocket：已连接`、`Microduck：在线`、初始状态“设备在线 — 按住按钮（或空格键）开始说话” |
| 鼠标按住 PTT | 通过；等到“请开始说话”后保持 0.8 s；对话新增 1 条 Mock 回答；无 console/page 错误 |
| 键盘空格按住 PTT | 通过；对话再新增 1 条 Mock 回答；无 console/page 错误 |
| 回答标记 | 鼠标轮：“【模拟回答】已收到 1.14 秒音频（54720 字节，57 帧）…”；键盘轮：“…已收到 1.20 秒音频（57600 字节，60 帧）…”，均注明未进行真实语音识别；界面显示“模拟”“mock”标签 |
| 两轮采集/播放指标 | 鼠标轮采集 1.14 s / 57 帧；键盘轮采集 1.20 s / 60 帧；播放均 3.603 s / 181 帧 / 172,958 bytes |
| 页面失去焦点/松开 | 代码路径已实现（pointerup/pointercancel/lostpointercapture/blur/visibilitychange）；仅鼠标+键盘释放被自动化覆盖 |

### 4.4 重连与异常清理

| 测试 | 方法 | 结果 |
|---|---|---|
| 后端断开后自动重连 | 停止后端约 30 s 后重启 | 设备日志显示 `disconnected` → 退避 `1→2→4→8 s` → `connected … server welcome received`；后端 `device_online` 恢复为 true（重启后 5 s 内） |
| 采集中 WebSocket 断开清理 | `hold_ptt.py` 保持录音时杀掉后端 | 设备日志：`capture stopped … reason=error`、`disconnected; local audio resources released`；`arecord` 消失、`pcm0c/pcm0p` 为 `closed`；随后自动重连 |
| 真实 Wi‑Fi 断网 | 会改动设备网络状态、超出 M0/M1 安全范围 | **NOT TESTED**（仅验证了 WebSocket/后端断开与进程重启触发的重连） |

### 4.5 REST API（实时验证）

证据：`docs/evidence/m1-rest-api.json`。

| 调用 | 结果 |
|---|---|
| `POST /api/session/stop`（结束既有） | 200，active=false |
| `POST /api/session/start {provider: mock}` | 200，active=true，provider=mock |
| `GET /api/session` / `GET /api/device` / `GET /api/providers` | 200；设备在线、mock:ok、qwen:blocked |
| `POST /api/session/stop` | 200，active=false |
| `POST /api/session/start {provider: qwen}` | **503**，detail=`DASHSCOPE_API_KEY is not set; QWEN_WORKSPACE_ID is not set; QWEN_MODEL is not set` |

### 4.6 音频质量指标（设备端 `AudioQualityMeter`）

一次真实 PTT 轮次（`cap-258e1795d7b64f3c`，0.78 s / 39 帧）通过 `/api/session.last_turn.capture_quality` 与设备日志均可读到：

```json
{
  "rms_dbfs": -34.86,
  "peak_dbfs": -23.36,
  "clipped_samples": 0,
  "first_100ms_rms_dbfs": -35.6,
  "first_100ms_peak_dbfs": -25.51,
  "samples": 18720
}
```

- 首 100 ms（已丢弃 300 ms 之后）峰值 -25.5 dBFS，没有 M0 中观察到的 0 dBFS 启动爆音；无削波。
- 风扇底噪约 -34.8 dBFS，与 M0 的 -35~-37 dBFS 一致。自动测试轮次为环境/风扇声（Mock 不做 ASR）；**真实语音内容采集在 M0 已验证**，M1 复用同一 AIC3104 采集链路。

### 4.7 Qwen 阻断验证

- 启动日志：`qwen=BLOCKED`。
- `/api/providers`：`qwen` available=false，reason=`DASHSCOPE_API_KEY is not set; QWEN_WORKSPACE_ID is not set; QWEN_MODEL is not set`；sdk_version=2.1.6。
- `POST /api/session/start {provider:qwen}` → 503（见 §4.5）。
- 未发起真实 Qwen 网络请求；未伪造任何文本/音频事件。

---

## 5. 实际硬件运行结果

| 项目 | 实测 |
|---|---|
| 麦克风 | AIC3104 `plughw:CARD=aic3104,DEV=0`，48 kHz/2ch；20 轮连续采集；每轮 33–40 帧（0.66–0.80 s）；浏览器轮次 57 帧（1.14 s，鼠标）/ 60 帧（1.20 s，键盘） |
| 启动瞬态 | 采集开始后丢弃 300 ms 数据（设备日志 `first 300 ms discarded`）；输出首 100 ms 峰值 -25.5 dBFS、无削波 |
| 采样转换 | 48 kHz 右声道 → 95 阶 FIR 低通 → 24 kHz mono；频响单测：1 kHz -0.0 dB、8 kHz -0.0 dB、12 kHz -59.8 dB、15 kHz -62.2 dB、18 kHz -63.2 dB、22 kHz -63.7 dB |
| 扬声器 | `aplay` 24 kHz mono S16_LE 独占播放；-Mock 固定 3.603 s / 181 帧每轮，20 轮 + 浏览器 2 轮均完整结束（`playback finished … reason=finished`）；用户首次测试确认从机器鸭听到了“模拟回答。链路测试成功。” |
| ALSA 释放 | 采集后 `pcm0c=closed`，播放后 `pcm0p=closed`；最终复核两者 `closed`，无 arecord/aplay 残留（仅 robotd 的既有 `[aplay] <defunct>` 僵尸） |
| 时延 | 20 轮：ready 平均 411 ms（含 300 ms 丢弃）；首文本 134–169 ms；首音频 211–261 ms；整轮约 4.1–4.2 s（含 3.6 s 播放） |
| 稳定性 | 20 轮无错误/断连；采集与播放交替正常；设备日志无异常栈 |
| 现有服务 | 测试结束：`duck-echo`、`mediad`、`padd`、`robotd`、`microduck-studio`、`tofd`、`configd` 全部 active、`NRestarts=0`；`duck-echo listening=false, music=false`；温度 soc 62.2°C / gpu 58.9°C；load 0.70/0.54/0.46（22:19 复核） |
| 未影响 | 未停止/重启/修改任何既有服务；未修改混音器；未执行机器人运动指令；未触发 duck-echo 动作 |

> 证据：`docs/evidence/m1-device-final-state.txt`、`m1-device-audio_bridge.log`、`m1-backend-20turns.log`、`m1-backend-quality-turn.log`、`m1-20turns-summary.json`、截图等。

---

## 6. 尚未完成 / 未测试事项

| 项目 | 状态 | 说明 |
|---|---|---|
| Qwen Realtime 真实会话 | **BLOCKED** | 无 API Key / Workspace / QWEN_MODEL；真实握手、模型响应、生成音频未执行（§7） |
| 真实美国网络下验证 Qwen | **NOT TESTED** | M0 只验证了本机代理美国出口；M1 未接入真实美国现场网络 |
| 真实 Wi‑Fi 断开/重连 | **NOT TESTED** | 仅验证 WebSocket 断开/后端重启后的重连与清理；关闭 Wi‑Fi 属于修改设备网络状态，未做 |
| 触摸屏 PTT（真实触摸硬件） | **NOT TESTED** | 使用 Pointer Events，与鼠标路径一致；自动化仅覆盖鼠标和键盘 |
| duck-echo 处于 listening/music 时共存 | **NOT TESTED（按设计拒绝）** | Bridge 会返回 `DUCK_ECHO_BUSY`；未实际切换 duck-echo 状态（安全约束） |
| 长时间浸泡/小时级稳定性 | **NOT TESTED** | 20 轮约 90 s + 若干测试；未做 >1 h 连续运行、内存/句柄泄漏、热趋势 |
| AEC/全双工/唤醒词 | 不在 M1 范围 | PTT 半双工已验收 |
| UI 登录/HTTPS/wss | 未实现 | M1 受信局域网假设；见 M2 建议 |
| 真实 TTS 延迟/流式打断 | 未实现 | Qwen 真实联调后评估 |
| 端到端用户说话内容识别 | Mock 不提供 ASR | 真实语音内容采集由 M0 验证；M1 自动轮次为环境声/风扇声；真实转写、回答待 M1‑AI |
| 测试报告中的 Qwen 事件映射 | 仅单元映射测试 | 实际 SDK 事件字段/行为以真实联调为准，可能存在差异 |
| 用户录音默认持久化 | 按设计禁止 | 仅显式 `DEBUG_RECORD_AUDIO=true` 可开启并自动清理；未在 M1 开启 |

### 6.1 M1 验收对照（PASS/BLOCKED/NOT TESTED）

| 验收点 | 状态 | 证据 |
|---|---|---|
| 20 次连续录音（设备真实麦克风） | **PASS** | 20 轮日志 + 每轮 capture frames/seconds（`m1-20turns-summary.json`） |
| 20 次连续播放（设备真实扬声器） | **PASS** | 每轮 `playback finished reason=finished frames=181`；轮次 20/20 |
| 录音结束 ALSA `closed` | **PASS** | `pcm0c=closed`（最终 + 每轮 no残留） |
| 播放结束 ALSA `closed` | **PASS** | `pcm0p=closed` |
| 左声道不进最终 PCM | **PASS** | 设备单测：左声道 ±12345 抖动输入 → 输出全 0；实现只取 channel 1 |
| 300 ms 启动瞬态不进 PCM | **PASS** | 采集线程在 discard 后才 ready/发帧；质量指针首 100 ms 峰值 -25.5 dBFS、无削波 |
| PTT 录音/播放交替 | **PASS** | 20 轮 + 浏览器两轮 |
| 设备断连自动重连 | **PASS（WebSocket）/ NOT TESTED（真实 Wi‑Fi）** | 后端停止/重启触发自动重连；采集中断开清理设备资源 |
| 不造成既有服务异常 | **PASS** | 全部 active，NRestarts=0，无错误日志；`duck-echo` 待机 |
| 不执行机器人运动指令 | **PASS** | 全代码/操作未调用运动接口；见 `AGENTS.md` 与日志 |
| 后端 REST/WS/会话/音频 | **PASS**（Mock 链路） | 单元测试 + live REST + 20 轮 + 浏览器 |
| Web Console PTT（鼠标/键盘） | **PASS** | `docs/evidence/m1-web-e2e.json` + 截图 |
| 网页仅在 `capture.ready` 后提示说话 | **PASS** | hook 逻辑 + 浏览器等待“请开始说话”成功；协议时序 |
| MockProvider 不伪装 ASR、明确模拟 | **PASS** | 不发送 transcript.*；system 条目 + 模拟标签；文本明确“未进行真实语音识别” |
| Qwen 适配器/接口/配置入口 | **PASS（代码与单测）** | `test_qwen_*` 通过；`/api/providers` 显示阻塞原因 |
| Qwen 真实握手/会话/文本/音频 | **BLOCKED** | 缺 API Key/Workspace/模型；`POST start qwen` 503；未发起真实请求 |
| 真实美国网络 Qwen 测试 | **NOT TESTED** | 无真实美国线路/现场网络；仅 M0 代理出口探测 |
| 触摸屏 PTT | **NOT TESTED** | 代码支持 Pointer Events；未在真实触摸屏上操作 |
| 长时浸泡 | **NOT TESTED** | 约 2 分钟连续轮次 + 状态观察，未做小时级 |

---

## 7. Qwen 接入状态

> **M1.1 更新**：本节保留 2026-12-17 的 M1 原始状态。当前 Qwen Provider 已切换到 Qwen‑Audio‑Realtime 3.1 模型族、北京/新加坡区域和 16 kHz 输入重采样；真实云端会话仍为 BLOCKED（缺 API Key/Workspace/模型）。最新状态与 Required Steps 见 [M1.1 验证报告](M1_1_Qwen_Realtime_Validation_Report.md)。

**当前状态：BLOCKED（未验收，不伪造成功）。**

已完成的准备工作：

- `dashscope 2.1.6` 已安装于 `backend/.venv`（官方要求 ≥ 2.0.1；独立 venv，未全局安装）。
- `QwenRealtimeProvider` 已实现完整接口、状态检查、SDK 调用路径（`Client(api_key, workspace, region)` → `client.audio.realtime.connect(model=…)` → `connect()` / `update_session()` / `append_audio()` / `commit()` / `create_response()` / `events()` / `close()`）与事件映射。
- `/api/providers`、Web Console Provider 区会显示 `QwenRealtime BLOCKED` 及具体缺失项。
- 配置入口：`DASHSCOPE_API_KEY`、`QWEN_WORKSPACE_ID`、`QWEN_REGION`、`QWEN_MODEL`（可选 `QWEN_VOICE`/`QWEN_INSTRUCTIONS`/`QWEN_WS_URL`）。

阻塞原因（实测）：

```text
DASHSCOPE_API_KEY is not set; QWEN_WORKSPACE_ID is not set; QWEN_MODEL is not set
```

未完成/未验证：

- 真实握手、`session.created/updated`、真实语音上传、真实转写/回答/音频事件、生成音频在 Microduck 上播放、首文本/首音频延迟、错误/断线处理——均未执行。
- 目标地域（美国弗吉尼亚 / 新加坡 / 北京）的模型上架情况与 Workspace 域名未确认。
- 真实美国网络（CES 现场）未验证。

要进入 M1‑AI，需要：

1. 提供目标地域的 API Key、Workspace ID、确认可用的 `QWEN_MODEL`（`qwen3.8-omni-*` 或 `qwen3.5-omni-*` 实时模型）。
2. 设置 `QWEN_REGION`（如 `us-east-1`），在控制台确认实时模型在所选地域可用；服务部署范围（Global/United States 等）按产品要求选择。
3. 在真实美国网络（或获授权的正式线路）执行真实会话测试，记录握手/首文本/首音频/播放完成/异常与断线；将结果补入本报告。
4. 若模型要求不同采样率，通过 `QWEN_*` 配置调整，并重新验证采集/播放参数；当前适配器按 24 kHz 配置路径实现。

官方参考：[M0 报告 §7](../docs/M0_Validation_Report.md) 中的区域、WebSocket 与 Python SDK 链接。

---

## 8. M2 建议

1. **M1‑AI 真实联调优先**：拿到 Key/Workspace 后先在笔记本（真实美国网络）验证 Qwen Realtime；确认模型、采样率、事件字段与延迟；把真实首字/首音频延迟与 24 kHz 播放完整性加入验收指标。
2. **生产化设备守护（需用户批准）**：M1 按任务书保持前台运行；M2 可评估用户级 systemd（`systemctl --user`）或项目自有服务、自动重启、看门狗、日志轮转、开机自启；不要改动既有 5 个系统服务。
3. **AEC/全双工评估（M2）**：当前 PTT 无法连续对话。若要“边说边听/打断”，评估 WebRTC AEC（webrtcdsp/WebRTC 库）在 RK3566 上的 CPU 与延迟、扬声器回采（当前 24 kHz 播放直接进入板载麦克风），并设计双工状态机；在验证前保持 PTT。
4. **duck-echo 共存策略**：M2 若需要“R3 本地语音 + AI 对话”并存，必须设计显式优先级/handoff（谁在何时持有 AIC3104），并在用户确认后实现；不要在 Bridge 中自动调用 duck-echo `set`。可考虑产品层面约定 AI 会话期间不启用 R3 / 或用户主动切换模式。
5. **音频质量提升**：评估麦克风增益/距离/降噪（webrtcdsp）在 Bridge 中的复用/参数；采集首帧已丢弃，仍建议加“可听/可见的 ready 提示音”（机器鸭或 UI）减少用户过早说话；考虑 24 kHz 直接采集 vs 48 kHz 后 FIR 重采样的 CPU/质量对比。
6. **安全加固**：`/ws/ui` 加本地会话 Token/CSRF 防护；对外场景使用 `wss://`（反向代理/TLS）、每设备独立 Token、轮换机制；Web Console 登录；防火墙规则参数化/安装脚本化；不要把设备端口暴露到公网。
7. **可观测性与长测**：30–60 min 浸泡（采集/播放循环）、Wi‑Fi 漫游/省电、内存/句柄/温度趋势；给会话指标增加分位数统计；记录 Provider 错误分类与重试策略；把 `evidence/` 自动化归档。
8. **测试自动化**：保留当前 16 个后端单测 + 10 个设备单测；增加故障注入（EBUSY、断开、坏帧、Provider 超时）、一个纯 Mock 设备模拟器用于 CI（无需硬件）；集成测试在硬件可用时运行；Web E2E 加触摸事件与失焦释放用例。
9. **真实 Wi‑Fi 断网测试**：在用户同意并准备恢复方式后，用可控方式模拟断网（例如路由器侧阻断/禁用设备 Wi‑Fi 接口），验证重连时间、会话恢复与资源释放；M1 仅验证了 WebSocket/后端的断开路径。
10. **机器人动作（M2/M3）**：如接入 Function Calling 控制动作，必须复用 robotd 的既有安全边界（急停、站立/上力条件、禁止 `walk` 等），并在 M2 单独评审；M1 工程不包含任何运动控制代码。
11. **用户体验**：当前 Mock 回答固定 3.6 s；真实 TTS 需更细粒度的音频缓冲策略（首块预缓冲、欠载处理、取消播放）；考虑服务端消息序列号/幂等与 UI 重连后状态恢复（当前重连收到 `ui.welcome` 会重置本地对话快照）。
12. **文档/配置管理**：把设备 IP、防火墙规则、Token 轮换、Provider 配置、演示前检查表（duck-echo 待机、设备在线、Provider 状态）纳入 `docs/deployment.md`； `.env`/设备 config 不进入 Git 或共享包。

---

## 附录 A：证据文件（`docs/evidence/`）

| 文件 | 内容 |
|---|---|
| `m1-20turns-summary.json` | 20 轮 PTT 的逐轮指标与汇总（0 错误，20/20） |
| `m1-ui-20turns.log` | 20 轮真实集成测试原始输出（UI 协议客户端） |
| `m1-ui-quality-turn.log` | 含音频质量指标的单轮测试输出 |
| `m1-final-tests.txt` | 最终后端 pytest / 设备 unittest / 前端构建输出 |
| `m1-backend-20turns.log`、`m1-backend-quality-turn.log`、`m1-backend-final.log` | 后端运行日志（含会话开始/结束、队列/播放、质量轮次） |
| `m1-device-audio_bridge.log` | 设备端 Audio Bridge 日志（采集/播放/重连/清理/质量指标） |
| `m1-device-final-state.txt` | 最终设备状态（服务、duck-echo、PCM、进程、温度） |
| `m1-web-e2e.json` | Chrome 真实点击/键盘两轮结果（无 console/page 错误） |
| `m1-web-01-online.png`、`m1-web-02-turn1-done.png`、`m1-web-03-turn2-keyboard.png` | Web Console 界面截图 |
| `m1-rest-api.json` | REST API 实测响应（含 Qwen 503 阻塞原因） |

## 附录 B：未纳入 Git 的本地文件（部署后生成）

- `backend/.env`（含设备 Token；不打印/不提交）
- `device/config/config.yaml`（含设备 Token，设备上 chmod 600）
- `backend/.venv/`、`web/node_modules/`、`web/dist/`、`logs/`、`data/`（若启用调试录音）
- 本机防火墙规则 `Microduck-M1-Backend-8000`（删除脚本：`scripts\fw_remove_m1.ps1`）；M0 旧规则 `Microduck-M0-TCP-Temp` 仍待按 `M0验证\scripts\fw_remove_temp.ps1` 清理

> 本报告中所有 PASS 均来自 2026-12-17 的实际运行命令与日志；BLOCKED/NOT TESTED 项没有用 Mock 结果替代，也没有编造 Qwen 的 Endpoint、Key、Workspace 或响应。
