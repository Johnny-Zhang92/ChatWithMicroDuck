# Microduck AI Companion — M1 / M1.1

一套在 **不修改现有 Microduck 机器人系统** 的前提下，为机器鸭增加“网页按键说话（PTT）→ 机器鸭麦克风 → 局域网 → 笔记本 AI Provider → 机器鸭扬声器 → 网页对话”的独立语音交互系统。

> **M1 状态**
> - **M1‑Core：完成并实测通过**（真实 AIC3104 采集 + 真实扬声器播放 + Wi‑Fi 双向通信 + React Web Console + MockProvider 闭环；20 轮连续录音/播放 0 错误；真实 Chrome 鼠标/键盘 PTT 通过）。
> - **M1.1（Qwen‑Audio‑Realtime）：代码适配完成，真实云端测试 BLOCKED**。Provider 已对齐官方 `qwen-audio-3.1-realtime-flash/plus`、北京/新加坡 workspace Endpoint、PTT `turn_detection=null`、输入 16 kHz PCM16 / 输出 24 kHz PCM16；输入侧在笔记本 Provider 内以 191 阶加窗 sinc 多相 FIR 做 24k→16k 抗混叠重采样（`dashscope 2.1.6`，独立 venv）。**因本地没有 `DASHSCOPE_API_KEY`、`QWEN_WORKSPACE_ID`、`QWEN_MODEL`，未建立任何真实 Qwen 会话**；系统会显示 `QwenRealtime 离线/BLOCKED`，并允许回退/切换到 MockProvider（模拟模式）。真实云端 smoke、20 轮中英文、美国网络与稳定性测试均未执行，详见 [M1.1 验证报告](docs/M1_1_Qwen_Realtime_Validation_Report.md)。

## 组成

```text
Microduck (Radxa ZERO 3W / RK3566 / Armbian 26.2.1)
  └─ audio_bridge (Python 标准库 + PyYAML, 无新增设备依赖)
       ├─ arecord  48 kHz/stereo → 丢前 300 ms → 取右声道 → FIR 低通 + 2:1 抽取 → 24 kHz mono S16_LE
       ├─ aplay    24 kHz mono S16_LE（独占播放）
       ├─ 只读查询 duck-echo control.sock（绝不 set）
       └─ WebSocket 客户端（Authorization: Bearer，主动外连、指数退避重连）

Windows 笔记本
  ├─ FastAPI + Uvicorn (backend/.venv)  :8000
  │    ├─ /ws/device  设备 WebSocket（设备 Token 鉴权）
  │    ├─ /ws/ui      Web Console WebSocket
  │    ├─ /api/*      health / device / session / providers
  │    ├─ DeviceManager / SessionManager / AudioRouter / ProviderManager
│    ├─ MockProvider + QwenRealtimeProvider（24k PCM → 16k 抗混叠重采样）
│    └─ QwenRealtimeProvider（官方 qwen-audio-3.1-realtime-flash/plus，北京 / 新加坡）
  └─ Web Console（React + TypeScript + Vite，构建后由 FastAPI 托管）
```

详细架构见 [docs/M1_Architecture.md](docs/M1_Architecture.md)，协议见 [shared/protocol.md](shared/protocol.md)，部署/启动见 [docs/deployment.md](docs/deployment.md)，M1 测试与证据见 [docs/M1_Implementation_Report.md](docs/M1_Implementation_Report.md)，M1.1 Qwen 核验见 [docs/M1_1_Qwen_Realtime_Validation_Report.md](docs/M1_1_Qwen_Realtime_Validation_Report.md)，证据在 `docs/evidence/`。

## 快速开始

前置：Microduck 与笔记本在同一可信局域网；Microduck 上 `duck-echo`/`robotd`/`mediad` 正常；笔记本 Python 3.12 + Node 24。

```powershell
# 1) 笔记本：后端虚拟环境（不要全局 pip install）
cd microduck-ai-companion
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 2) 前端构建
cd web
pnpm install
pnpm build
cd ..

# 3) 本地密钥（勿提交）
#    backend/.env 与 device/config/config.yaml 需使用同一个随机 token
python scripts\rotate_token.py

# 4) 启动后端（默认 0.0.0.0:8000，AI_PROVIDER=mock）
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000   # cwd: backend

# 5) Microduck 上启动 Audio Bridge（前台，radxa 用户，无 sudo、无 systemd 改动）
ssh radxa@<microduck-ip>
cd /home/radxa/microduck-ai-companion/device
python3 -m audio_bridge.main --config /home/radxa/microduck-ai-companion/device/config/config.yaml

# 6) 笔记本浏览器打开 http://127.0.0.1:8000/ ，按住 PTT 说话
```

笔记本防火墙必须允许 Microduck 的 IP 访问 **TCP 8000**（单独的 M1 规则，不复用 M0 临时规则）。管理员 PowerShell：

```powershell
& '.\scripts\fw_add_m1.ps1'      # 添加（UAC）: 仅 192.168.1.111 → TCP 8000, Private
& '.\scripts\fw_remove_m1.ps1'   # 删除
```

完整配置、Qwen 接入步骤和排错见 [docs/deployment.md](docs/deployment.md)。

## 目录

```text
microduck-ai-companion/
├── backend/
│   ├── app/{main.py,config.py} + api/ core/ providers/ models/
│   ├── assets/mock_response.wav     # 24 kHz mono，固定模拟回答音频（非 ASR）
│   ├── tests/                       # 30 个 pytest 用例
│   ├── requirements.txt / .env（本地，忽略）
│   └── .venv/（本地，忽略）
├── device/
│   ├── audio_bridge/{main,audio_capture,audio_playback,audio_processor,ws_client,device_state,config}.py
│   ├── tests/                       # 10 个 unittest 用例（设备上运行）
│   ├── config.example.yaml
│   └── config/config.yaml（本地，忽略，含 token）
├── web/                             # React 19 + TypeScript + Vite
├── shared/protocol.md               # v1 协议
├── tests/integration/               # 真实设备/浏览器集成脚本与说明
├── scripts/                         # 防火墙、token、日志摘要等辅助脚本
├── docs/
│   ├── M0_Validation_Report.md      # M0 报告（附证据 M0_evidence/）
│   ├── M1_Architecture.md
│   ├── M1_Implementation_Report.md
│   ├── deployment.md
│   └── evidence/                    # M1 截图、JSON、日志
└── logs/                            # 本地运行日志（忽略）
```

## 关键实测结果（2026-12-17）

| 项目 | 结果 |
|---|---|
| 设备/后端连接 | 设备 `192.168.1.111` 主动连接 `192.168.1.110:8000/ws/device`，Token 鉴权通过 |
| 20 轮 PTT | 20/20 完成，0 错误；每轮采样 0.66–0.80 s（33–40 帧），Mock 音频 3.603 s（181 帧）完整播放 |
| 时延（20 轮） | 采集 ready 平均 411 ms；首个文本 134–169 ms；首个音频 211–261 ms；整轮 4.10–4.20 s（含 3.6 s 固定音频） |
| Web Console | 真实 Chrome：鼠标按住 + 空格键两轮均完成；无控制台/页面错误；截图见 `docs/evidence/` |
| 重连/清理 | 后端断开时设备按 1→2→4→8 s 退避重连；采集中断时 `arecord` 退出、ALSA PCM `closed`、日志 `local audio resources released` |
| 服务影响 | `duck-echo/mediad/padd/robotd/microduck-studio` 全程 active、`NRestarts=0`；未执行任何运动指令 |
| Qwen | **BLOCKED**：无 API Key / Workspace / 模型配置；未进行真实会话（详见报告） |

## 重要限制

- **MockProvider 不做语音识别**，所有回答均带“模拟”标记；页面上用户转写区不会出现伪造识别文本。
- PTT 半双工；不支持 AEC、全双工打断、唤醒词（M2）。
- AIC3104 独占；AI 会话期间必须保持 `duck-echo` 为待机（`listening=false`），否则 Bridge 按 `DUCK_ECHO_BUSY` 拒绝——它不会停止或修改 duck-echo。
- 真实 Wi‑Fi 断网重连未做破坏性测试（只测试了后端/WebSocket 断开、进程重启）；详见报告。
- 局域网 `ws://` 无 TLS；设备 Token 仅保护 `/ws/device`，UI 未加独立 Token（适配受信局域网/隔离便携路由器）。

## 安全边界

- 不重刷系统、不升级固件、不改舵机标定、不执行机器人运动指令。
- 不停止/重启/修改 `robotd`、`padd`、`mediad`、`duck-echo` 及 systemd 状态。
- 不调用 duck-echo 的 `set` 接口；只读 `status`。
- 设备不开放入站端口；不暴露 Flask/Web 端口到公网。
- 密钥只从环境变量/本地 `.env`/设备 config 读取，不打印、不写入日志、不入库（`.gitignore` 已覆盖）。
- 用户原始录音默认不持久化；调试录音需显式 `DEBUG_RECORD_AUDIO=true` 且带过期清理。
- 设备上不安装第三方 Python 包；笔记本依赖全部在 `backend/.venv` 与 `web/node_modules` 本地。

## 测试

```powershell
# 后端单元测试（30 个）
cd backend
.\.venv\Scripts\python.exe -m pytest -q

# 设备 DSP 单元测试（10 个，在设备上运行）
ssh radxa@192.168.1.111 "cd /home/radxa/microduck-ai-companion/device && python3 -m unittest discover -s tests"

# 真实设备集成（后端 + Audio Bridge 运行中）
python tests\integration\m1_ui_client_test.py --turns 20 --hold 0.8
python tests\integration\web_e2e.py --hold 0.8
```

## Qwen‑Audio‑Realtime 接入（M1.1，当前 BLOCKED）

官方 Qwen‑Audio‑Realtime 的区域只有 **北京（`cn-beijing`）** 与 **新加坡（`ap-southeast-1`）**；当前模型族为 `qwen-audio-3.1-realtime-flash`（先测）与 `qwen-audio-3.1-realtime-plus`。**不要配置 `us-east-1`**——M1.1 的 Provider 会明确拒绝该区域。官方 Endpoint 模板：

```text
北京:   wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model={model}
新加坡: wss://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/realtime?model={model}
认证:   Authorization: Bearer {DASHSCOPE_API_KEY}（SDK 从 backend/.env 读取，不在前端/设备/日志中出现）
```

音频格式：Microduck → Provider 仍是 M1 的 24 kHz mono PCM16；Provider 内部重采样到 **16 kHz PCM16 mono** 上传，模型返回 **24 kHz PCM16 mono** 直接送设备播放（设备侧无需改动）。

本地配置（**不要把 Key 发到聊天窗口**；只写入 `backend/.env`，不要提交 Git）：

```dotenv
DASHSCOPE_API_KEY=
QWEN_WORKSPACE_ID=
QWEN_REGION=cn-beijing
QWEN_MODEL=qwen-audio-3.1-realtime-flash   # 需要对比时可改为 ...-plus
AI_PROVIDER=qwen                          # 或保持 mock；Web Console 也可按会话选择 Provider
```

配置后重启后端，先做不连接 Microduck 的第一阶段 smoke：

```powershell
backend\.venv\Scripts\python.exe tests\integration\qwen_smoke_test.py `
  --wav tests\integration\assets\qwen_smoke_zh.wav `
  --out docs\evidence\m1_1-qwen-smoke-zh.json
```

脚本在配置不完整时输出 `status: BLOCKED` 并以退出码 2 结束，且**不发起任何网络请求**；配置完整后才连接、等待 `session.created/session.updated`、上传新生成的非敏感测试短句、commit/response.create，并记录文本、音频字节、延迟与错误。当前尚未执行真实 smoke/闭环/20 轮测试，所有真实项均标为 BLOCKED 或 NOT TESTED。

## 文档索引

- [M0 验证报告](docs/M0_Validation_Report.md)（原始证据：`docs/M0_evidence/`）
- [M1 架构](docs/M1_Architecture.md)
- [M1 实施与测试报告](docs/M1_Implementation_Report.md)
- [M1.1 Qwen Realtime 验证报告](docs/M1_1_Qwen_Realtime_Validation_Report.md)
- [部署与运行](docs/deployment.md)
- [通信协议](shared/protocol.md)
- [集成测试说明](tests/integration/README.md)

## 便携版（Windows x64）

把笔记本侧的后端、已构建前端、Python 运行时和依赖整理成一个文件夹，目标笔记本不需要安装 Python/Node：

```powershell
# 先准备好 web/dist（已构建可跳过）和 backend/.venv
cd web; pnpm build; cd ..

# 构建到 dist\MicroduckVoice-win-x64（默认不带 backend/.env）
powershell -ExecutionPolicy Bypass -File deploy\portable\build.ps1

# 需要把本机密钥一并带走的内部迁移包
powershell -ExecutionPolicy Bypass -File deploy\portable\build.ps1 -IncludeEnv
```

构建脚本、启动脚本、防火墙脚本和换机说明都放在 `deploy/portable/`。便携包不要提交到 Git；需要分发时使用 GitHub Release 或内部共享，且不要上传包含 `backend/.env` 的包。
