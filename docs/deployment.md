# M1 部署与运行指南

适用：Windows 笔记本（Python 3.12 + Node 24）+ Microduck（Radxa ZERO 3W，Armbian 26.2.1）。
本指南不修改 Microduck 系统镜像、固件、舵机标定或既有服务。

## 1. 拓扑与前置条件

- 笔记本与 Microduck 在同一可信局域网（或独立便携路由器），不使用 CES 公共 Wi‑Fi 做设备互访。
- 笔记本示例地址 `192.168.1.110`；Microduck 示例地址 `192.168.1.111`（mDNS 名 `duck-0fb4.local`）。以实际 DHCP 为准。
- **笔记本 IP 会随 DHCP 变化**（例如 2026-12-18 变为 `192.168.1.107`）。设备 config 的 `server.url` 指向的是笔记本 IP，变化后必须更新设备配置并重启 Audio Bridge；建议在路由器里为笔记本和设备做 DHCP 固定租约，或使用可解析的固定主机名。处理步骤：
  ```powershell
  # 笔记本上查看当前 IP
  Get-NetIPAddress -InterfaceAlias '以太网 2' -AddressFamily IPv4 | Select-Object IPAddress
  # 更新 device\config\config.yaml 的 server.url 为 ws://<新 IP>:8000/ws/device
  scp device\config\config.yaml radxa@192.168.1.111:/home/radxa/microduck-ai-companion/device/config/config.yaml
  ssh radxa@192.168.1.111 "chmod 600 /home/radxa/microduck-ai-companion/device/config/config.yaml"
  # 在设备上优雅重启 Bridge（只停止本项目进程）
  ssh radxa@192.168.1.111 "kill -TERM \$(pgrep -f '^python3 -u -m audio_bridge.main')"
  # 再按 §4.3 启动
  ```
  笔记本防火墙规则限制的是**设备来源 IP**（`RemoteAddress=192.168.1.111`），只要设备 IP 不变，笔记本 IP 变化不需要改规则。
- Microduck 上 `duck-echo`、`robotd`、`mediad`、`padd`、`microduck-studio` 正常；**`duck-echo` 必须为待机（`listening=false`）**。
- 不能同时运行其他占用 AIC3104 的进程；本方案不修改混音器。

## 2. 获取代码与本地密钥

```powershell
cd E:\OneDrive\欣旺达\11.MICRODUCK\microduck-ai-companion

# 生成本地随机 token（同时写入 backend\.env 与 device\config\config.yaml，且不打印 token）
python scripts\rotate_token.py
python scripts\verify_token_match.py   # 只输出长度/是否匹配，不输出 token
```

- `backend/.env`（git-ignored）：
  ```dotenv
  MICRODUCK_BIND_HOST=0.0.0.0
  MICRODUCK_BIND_PORT=8000
  LOG_LEVEL=INFO
  MICRODUCK_DEVICE_TOKEN=<随机 token>
  AI_PROVIDER=mock
  DEBUG_RECORD_AUDIO=false
  # Qwen 配置见 §7
  ```
- `device/config/config.yaml`（git-ignored，设备上 chmod 600）：
  - `server.url: ws://192.168.1.110:8000/ws/device`
  - `auth.token` 与 `.env` 一致
  - `audio.capture_device/playback_device: plughw:CARD=aic3104,DEV=0`
  - `capture_rate: 48000`、`capture_channels: 2`、`capture_channel_index: 1`、`target_rate: 24000`、`chunk_ms: 20`、`discard_ms: 300`
- 不要把这两个文件提交到 Git；`.gitignore` 已覆盖。

## 3. 笔记本后端

```powershell
cd microduck-ai-companion
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
# 开发/测试额外：
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
```

Web 前端（React/Vite）：

```powershell
cd web
pnpm install
pnpm build
cd ..
```

启动后端（前台；日志可重定向到 `logs/`）：

```powershell
cd backend
..\backend\.venv\Scripts\python.exe -u -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

验证：

```powershell
curl http://127.0.0.1:8000/api/health
# 浏览器打开 http://127.0.0.1:8000/
```

- FastAPI 会在 `web/dist` 存在时托管前端；否则根路径给出构建提示。
- M1 默认 `AI_PROVIDER=mock`。真实 Qwen 会话需按 §7 配置。

### Windows 防火墙（需要用户授权）

设备主动连接笔记本 TCP 8000。按任务书 “不复用 M0 临时规则”，使用独立规则：

```powershell
# 管理员 PowerShell（会弹出 UAC）
& '.\scripts\fw_add_m1.ps1'      # 规则名 Microduck-M1-Backend-8000，仅 192.168.1.111 → TCP 8000，Private
& '.\scripts\fw_remove_m1.ps1'   # 结束时删除
```

- 若 Microduck 的 IP 变化，需要更新规则的 `RemoteAddress`（或按实际网络重新添加）。
- 不要关闭 Windows 防火墙，不要放开公网。
- 旧规则 `Microduck-M0-TCP-Temp`（18080–18081）与 M1 无关，按 M0 报告清理（`M0验证\scripts\fw_remove_temp.ps1`）。

## 4. Microduck Audio Bridge

不需要 sudo，不需要 systemd，不安装任何 pip 包（设备 Python 3.13 已有 PyYAML）。

### 4.1 部署（从笔记本）

```powershell
ssh radxa@192.168.1.111 "mkdir -p /home/radxa/microduck-ai-companion/device/config /home/radxa/microduck-ai-companion/device/tests /home/radxa/microduck-ai-companion/logs"
scp -r device\audio_bridge device\tests device\requirements.txt device\config.example.yaml radxa@192.168.1.111:/home/radxa/microduck-ai-companion/device/
scp device\config\config.yaml radxa@192.168.1.111:/home/radxa/microduck-ai-companion/device/config/config.yaml
ssh radxa@192.168.1.111 "chmod 600 /home/radxa/microduck-ai-companion/device/config/config.yaml"
```

### 4.2 部署前检查（只读）

```bash
ssh radxa@192.168.1.111
cd /home/radxa/microduck-ai-companion/device
python3 -m unittest discover -s tests          # 10 个 DSP/质量指标单测
python3 -m audio_bridge.main --config /home/radxa/microduck-ai-companion/device/config/config.yaml --check
```

`--check` 输出安全配置摘要和只读 duck-echo 状态；只有 `ready:yes`（`listening=false`、`music=false` 且 socket 可读）才适合启动 AI 会话。

### 4.3 前台运行

```bash
cd /home/radxa/microduck-ai-companion/device
python3 -u -m audio_bridge.main --config /home/radxa/microduck-ai-companion/device/config/config.yaml
```

看到日志：

```text
connected to ws://192.168.1.110:8000/ws/device
server welcome received (heartbeat=5.0s)
```

即成功。设备日志同时写入配置中的 `logging.file`（默认 `/home/radxa/microduck-ai-companion/logs/audio_bridge.log`）。
停止：在该终端 Ctrl‑C（SIGINT/SIGTERM 都会清理 arecord/aplay 并释放 ALSA）。不要在设备上创建 systemd 服务（M1 约束）。

## 5. 使用 Web Console

1. 浏览器打开 `http://127.0.0.1:8000/`（或 `http://192.168.1.110:8000/`，本机防火墙对非 Microduck 来源默认拒绝，建议在本机打开）。
2. 确认右上角 `WebSocket：已连接`、`Microduck：在线`；Provider 区显示 `MockProvider 可用`、`QwenRealtime BLOCKED`（无配置时）。
3. 按住大圆按钮（鼠标/触摸），或聚焦按钮后按住空格/回车。
4. 先等待状态变为“请开始说话（正在录音）”——这是设备丢弃 300 ms 启动瞬态后发来的 `audio.capture.ready`。
5. 对着 Microduck 的麦克风说话；松开按钮。
6. 页面显示“正在处理 / 生成回答…”→“Microduck 正在说话…”；对话区出现带“模拟”标记的回答，机器鸭扬声器播放模拟音频。
7. 在打印答案后回到“设备在线…”，即可开始下一轮。

注意：MockProvider 不做语音识别；用户转写区为空，回答文本会明确说明“未进行真实语音识别”。真实识别仅在 QwenRealtime 配置成功后出现。

## 6. 测试

```powershell
cd microduck-ai-companion

# 后端 30 个单元测试
cd backend
.\.venv\Scripts\python.exe -m pytest -q
cd ..

# 设备测试在设备上跑（见 §4.2）；本机也可跑 DSP 测试：
cd device; python -m unittest discover -s tests; cd ..

# 真实设备集成（前后端与设备在线、会话可开始）
python tests\integration\m1_ui_client_test.py --turns 20 --hold 0.8
python tests\integration\web_e2e.py --hold 0.8
```

## 7. Qwen‑Audio‑Realtime 配置（M1.1，当前 BLOCKED）

先确认：`AI_PROVIDER` 默认 mock，不影响 M1-Core。M1.1 的真实云端需以下全部条件（**当前本地配置不满足**：`DASHSCOPE_API_KEY`、`QWEN_WORKSPACE_ID`、`QWEN_MODEL` 均未设置）：

1. 阿里云百炼（Model Studio）目标地域已开通，且 Qwen‑Audio‑Realtime 模型在控制台上架。官方当前只列出：
   - 中国（北京）`cn-beijing`；
   - 新加坡 `ap-southeast-1`。

   **没有美国弗吉尼亚区域**；`us-east-1` 会被 Provider 拒绝。M1.1 的目标模型是 `qwen-audio-3.1-realtime-flash`（先测）与 `qwen-audio-3.1-realtime-plus`。
2. 使用**对应地域**的 API Key 与 Workspace ID。官方 Endpoint（由 `region + workspace` 生成，`?model=` 由 SDK 追加）：
   - 北京：`wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model={model}`
   - 新加坡：`wss://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/realtime?model={model}`
   - 认证：`Authorization: Bearer {DASHSCOPE_API_KEY}`（只由笔记本后端 SDK 发送；不进入前端、设备或日志）。
3. 在 `backend/.env` 中设置（值不要提交、不要发到聊天窗口）：
   ```dotenv
   DASHSCOPE_API_KEY=<key>
   QWEN_WORKSPACE_ID=<workspace-id>
   QWEN_REGION=cn-beijing
   QWEN_MODEL=qwen-audio-3.1-realtime-flash
   AI_PROVIDER=qwen            # 可选；也可保持 mock 并在 Web Console 选择会话 Provider
   # QWEN_VOICE=longanqian_v3.1
   # QWEN_INSTRUCTIONS=你是一只友好的机器鸭，回答保持简短...
   # QWEN_WS_URL=              # 正常留空，使用 region + workspace 官方 Endpoint
   ```
4. 依赖：`dashscope >= 2.1.6`（当前 `backend/.venv` 为 2.1.6），以及安全技能
   `look_at_person` 使用的 `numpy`、`opencv-python-headless`（均见
   `backend/requirements.txt`，只装进 `backend/.venv`）。设备端仍只使用标准库。
5. 重启后端；`GET /api/providers` 的 `qwen.available` 应为 `true`，`details.real_session_tested` 仍为 `false`（真实测试后由测试记录/报告体现，而不是自动置真）。
6. 先执行第一阶段 smoke（**不连接 Microduck**；测试语音必须用新生成/新录制的无敏感内容短句，不要使用 M0 原始录音）。仓库提供刚生成的 24 kHz 合成短句：
   ```powershell
   backend\.venv\Scripts\python.exe tests\integration\qwen_smoke_test.py `
     --wav tests\integration\assets\qwen_smoke_zh.wav `
     --out docs\evidence\m1_1-qwen-smoke-zh.json
   backend\.venv\Scripts\python.exe tests\integration\qwen_smoke_test.py `
     --wav tests\integration\assets\qwen_smoke_en.wav `
     --out docs\evidence\m1_1-qwen-smoke-en.json
   ```
   - 配置不全时脚本输出 `status: BLOCKED`、退出码 2，并明确 `network_attempted: false`；不会伪装成功。
   - smoke 通过只说明 API 握手/文本/音频链路成功；模型理解与语音质量必须人工听检。脚本记录 Endpoint（masked）、Region、Model、握手耗时、文本、音频字节/时长、首文本/首音频延迟、事件序列与错误。
7. 真实语音阶段：先确保 `AI_PROVIDER=qwen` 或 Web Console 选择 `QwenRealtime`，再按 M1.1 任务书进行 10 轮中文 + 10 轮英文 PTT、20 轮连续、真实美国网络（北京/新加坡两地域）与 60–120 分钟稳定性测试；具体步骤、记录字段和当前 BLOCKED/NOT TESTED 状态见 [M1.1 验证报告](M1_1_Qwen_Realtime_Validation_Report.md)。**不要用系统代理的美国出口冒充真实美国网络。**
8. 如果模型/地域/参数不匹配：后端返回 `provider_error`，会话回到 IDLE；按官方文档核对 Workspace、Region、Model 在控制台是否可用。Region 只能 `cn-beijing` / `ap-southeast-1`；Model 只能 `qwen-audio-3.1-realtime-flash` / `qwen-audio-3.1-realtime-plus`。

音频格式：设备仍送 24 kHz mono PCM16；Provider 内 191 阶加窗 sinc 多相 FIR 做 24k→16k 抗混叠重采样后以 16 kHz PCM16 mono 上传；模型返回 24 kHz PCM16 mono 直接交给设备播放（输出无需重采样）。

> 没有 API Key/Workspace 时，`/api/providers` 显示 `qwen` 离线/BLOCKED 及缺失项，Web Console 默认会话 Provider 不可用时会回退到 MockProvider（明确标“模拟模式”并显示降级提示），用户也可以在结束会话后手动选择 Mock 做工程测试。`/api/session/start` 指定 `qwen` 会返回 503；这是设计行为，不是故障。Mock 永远不会伪装为真实 AI 回答。

## 8. 排错

| 现象 | 检查/处理 |
|---|---|
| UI 显示设备离线 | 设备 config 的 `server.url` 是否指向当前笔记本 IP；M1 防火墙规则是否允许 `192.168.1.111 → TCP 8000`；后端日志 `/ws/device` 是否出现 401（token 不一致）；设备日志是否在重连 |
| 401/4401 鉴权失败 | `backend/.env` 与设备 `config.yaml` 的 token 必须一致；执行 `scripts\verify_token_match.py`（只输出长度/匹配） |
| `device.error DUCK_ECHO_BUSY` | duck-echo 处于 `listening=true` 或 `music=true`，或 control.sock 不可读。保持/恢复 duck-echo 待机；不要由 Bridge 停止它；`python3 -m audio_bridge.main --check` 查看 |
| `ALSA_BUSY` | 有其它进程占用 AIC3104（可能是 robotd 音效或 duck-echo 刚启动）。稍后重试；不要 kill 既有服务 |
| 按了按钮但一直“麦克风准备中” | 查看设备日志/arecord 是否失败；确认 `/dev/snd` 未被占用；`arecord` 设备名为 `plughw:CARD=aic3104,DEV=0` |
| 设备播放了但用户没听到 | 用本机 `aplay /tmp/...` 验证设备；确认音量文件幅度；检查是否被其他服务占用；M0 扬声器测试可作为对照 |
| 浏览器 404 / 页面空白 | 重新 `pnpm build`；后端启动时 `web/dist` 需存在 |
| 监听端口冲突 | `Get-NetTCPConnection -LocalPort 8000`；只停止本项目后端进程 |
| Qwen 显示 BLOCKED | 按 §7 检查 `DASHSCOPE_API_KEY` / `QWEN_WORKSPACE_ID` / `QWEN_MODEL` 是否已写入 `backend/.env`；Region 只能 `cn-beijing` 或 `ap-southeast-1`；Model 只能 `qwen-audio-3.1-realtime-flash/plus`；依赖需 `dashscope >= 2.1.6` |
| Qwen 握手 401/403 或超时 | 检查 API Key 与 Workspace 是否属于同一地域、控制台模型是否已开通、当前笔记本能否出站访问 `*.maas.aliyuncs.com:443`；不要自行改 Endpoint 或用 `us-east-1`。查看后端日志中 `Qwen Realtime event: session.created/updated` 与错误类型 |
| 选择 Qwen 后无法语音对话 / 会话启动失败 | 确认 `QWEN_MODEL` 在对应地域可用；首轮先跑 §7 的 smoke 脚本。失败时结束会话，在 Web Console 选择 MockProvider（模拟模式）做工程测试；不要在失败时谎称真实 AI 成功 |
| 想停止/清理 | 后端 Ctrl‑C；设备 Ctrl‑C；删除 M1 防火墙规则（`scripts\fw_remove_m1.ps1`）；保留原始服务不动 |

## 9. 数据与隐私

- 默认不保存用户音频；`GET /api/session` 仅内存会话/对话。
- 只有显式设置 `DEBUG_RECORD_AUDIO=true` 才会把设备上传的 24 kHz PCM 写至 `data/debug_audio/capture_*.pcm`，启动时按 `DEBUG_AUDIO_RETENTION_HOURS` 自动清理旧文件；调试后请手动删除。
- Token、API Key 仅存在本地忽略文件/环境变量；不要在聊天、日志、工单或截图中粘贴。
- 设备日志只记录状态、字节数、序号和音频质量指针（RMS/峰值），不记录音频内容。

## 10. 安全机器人技能（2026-12-25 用户批准范围）

设计与安全边界见 [Safe_Skills.md](Safe_Skills.md)。部署/排错要点：

- 设备端新增和修改的文件只有
  `device/audio_bridge/main.py`、`device/audio_bridge/robot_skills.py`（标准库）；
  更新并将 Audio Bridge 重启后，hello 中会声明 `safe_skills` 能力。不要修改
  robotd/padd/mediad/duck-echo 的服务配置或单元。
- 模型可调用的工具只有 `quack`、`nod`、`shake_head`、`look_forward`、
  `look_at_person`；`walk`/`stand`/`sit` 等不在工具列表中，后端和设备端各有白名单。
- 头部技能只有在机器人已由现有手柄/Studio 站稳、回中、扭矩确认且行走策略**已经**
  运行时才执行；`robot_not_ready` 是设计内的安全拒绝，不是故障。音频占用或
  duck-echo 忙时，`quack` 会返回 `duck_echo_busy` / `audio_busy`。
- `look_at_person` 默认访问 `http://<设备 WebSocket 对端 IP>:8080/frame`（mediad
  既有接口）；需要覆盖时在 `backend/.env` 设置 `MICRODUCK_CAMERA_URL`。画面只在
  内存处理，不保存、不写日志；没有新增设备端口或防火墙规则。
- 安全技能冒烟（不需要 Microduck 动作）：
  ```powershell
  backend\.venv\Scripts\python.exe tests\integration\qwen_skill_smoke.py `
    --wav tests\integration\assets\qwen_skill_nod_zh.wav `
    --out docs\evidence\qwen-tools-smoke-nod-v3.json
  ```
- 真机语音验证必须由用户按 PTT 说出“点点头/摇摇头/看前面/嘎一声/看看我”；合成
  音频经笔记本扬声器并不保证设备麦克风能听清。验收结果和未完成项见
  [Safe_Skills.md](Safe_Skills.md) §6。
