# Microduck AI Companion — CES 2027 Web Console UI 升级报告

- 日期：2026-12-18（Asia/Shanghai）
- 分支：`feat/ces-neon-dashboard`
- 基线提交：`5ce50c9`（升级前的完整工作树）
- 实现提交：`a6ee641`（Web Console、视觉组件、测试与证据）
- 本轮范围：仅 Web 前端视觉与交互展示；后端、设备、Provider、协议、PTT 状态机未修改。

## 1. 原页面问题（含 UI-0 现状检查）

### 1.1 项目与基线

UI-0 检查时项目目录**还不是 Git 仓库**。为满足“独立分支 + 不丢弃现有修改 + Git Commit”的要求，先初始化仓库并把当时完整工作树提交为基线 `5ce50c9`，再从基线创建 `feat/ces-neon-dashboard` 分支。升级前截图：

![升级前 Web Console](evidence/ui0-before.png)

- 技术栈：React 19.3.1、TypeScript 7.0.2（strict）、Vite 8.4.4、纯 CSS；无 CSS 框架、无图标库。
- 状态管理：`web/src/hooks/useCompanion.ts` 中的单一 hook 持有 WebSocket、设备、会话、Provider、对话、流式字幕和 PTT 状态。
- 原页面结构：`web/src/App.tsx` 单文件约 343 行，`styles.css` 约 6.8 KB；页面主要是两列调试卡片。
- 后端接口/WebSocket 绑定：`/ws/ui`、`/api/health`、`/api/session`；`ptt.start` / `ptt.stop`、`session.start` / `session.stop`、`ui.hello`。UI-0 截图时后端默认 Provider 已是 QwenRealtime，设备在线。
- 原页面截图采集：Chrome 158.0.8127.108，视口 1440×1100；保存在 `docs/evidence/ui0-before.png` / `ui0-before.json`。
- 附件/资源检查：工作区与可访问的图片目录中没有找到用户提到的“霓虹蓝紫色效果图”文件，也没有可用的 Microduck 真实产品图或模型渲染图。因此本次按文字规范实现，没有伪造与真实设备外形不符的硬件图片。

### 1.2 原页面问题

1. 整体是工程调试页：顶部只有标题和状态标签，两张主要卡片信息密集，缺少品牌层级和产品展示感。
2. 麦克风按钮只是绿色圆形，录音/准备/处理/播放状态的视觉区分弱，没有状态联动声场。
3. Provider 只要配置可用就显示“可用”，没有把**配置完整度**与**当前真实会话连接**分开。
4. 调试信息占据主体区域，缺少分析洞察；“ui.hello received”握手提示还会作为技术横幅出现在页面上。
5. 对话区域没有轮次、输入音频提交状态，也没有针对“服务商不返回用户语音转写”的表达。
6. 没有移动端布局、减少动效开关；页面视觉比较素，缺少适合 CES 展示的层次与光效。

## 2. 新版视觉设计

### 2.1 视觉语言

- 深蓝黑底（`#050816`）叠加青/蓝/紫径向光晕与细网格；页面卡片使用半透明深色玻璃、低透明度蓝紫边框、内高光与柔和阴影。
- 青蓝渐变（#67e8f9 → #818cf8 → #c084fc）作为品牌主色，用于 Logo、主标题、麦克风、主按钮、导航激活态和波形。
- 统一圆角、间距、字体和阴影；中文使用系统字体栈，数字使用等宽数字风格。
- 动效：麦克风呼吸光、状态点脉冲、设备光环、录音/播放声场；所有动效都具备 `prefers-reduced-motion` 关闭规则，且设置区有“减少动态效果”开关。
- 页面不使用外部字体、CDN、图片贴图或新增 UI 依赖；Logo 与图标全部为内联 SVG。

### 2.2 布局

- 顶部导航栏：Microduck 品牌标记、产品名、简短说明；右侧为 WebSocket、Microduck、会话三个状态标签。
- 左侧导航：总览、对话记录、设备状态、Provider、分析洞察、设置；全部是当前单页中的真实锚点，未制作空功能页。
- 中央语音 Hero：欢迎标题“你好，欢迎使用 Microduck AI Companion”、大尺寸圆形 PTT 按钮、两侧状态声场、当前语音状态、开始/结束会话按钮。
- 右侧三张状态卡片：设备状态、Provider 状态、会话状态。
- 下方：分析洞察（5 个指标卡）、对话记录、设置（减少动效）与默认折叠的调试信息。
- 桌面端 1440 宽度为首屏重点；在 1080 / 820 / 640 / 420 像素断点下，侧栏变为横向导航，卡片和指标自动重排，390 像素宽度下无横向滚动。

### 2.3 语音状态与声场

状态文案由前端 `lib/voiceStatus.ts` 统一生成，覆盖：

| 状态 | 页面文案/视觉 |
|---|---|
| 设备连接中 | “设备连接中 — 正在连接控制台…”（等待时黄色调） |
| 设备离线 | “设备离线 — 等待 Microduck Audio Bridge 连接” |
| 麦克风准备中 | “麦克风准备中（正在丢弃启动瞬态 300 ms）…” |
| 请开始说话 | 只在收到 `audio.capture.ready` 后显示“请开始说话（正在录音）” |
| 正在录音 | 未就绪时“正在录音…”，录音状态紫色 |
| 正在处理 | 采集结束、尚无首段文本时“正在处理…” |
| AI 正在生成回答 | 已收到文本流时“AI 正在生成回答…” |
| Microduck 正在播放 | `PLAYING` 状态“Microduck 正在播放回答…” |
| 会话结束 | 结束后显示“会话已结束 — 按住按钮（或空格键）开始新会话” |
| 错误 | 错误提示横幅 + 红色状态/高亮文字 |

左侧和右侧声场柱形**只在真实 `RECORDING` / `PLAYING` 状态出现动画**，不在其他状态伪装为实时振幅。页面明确写着“声场动画仅随录音 / 播放状态联动，不代表实时音频振幅”。浏览器验收也验证了录音时两侧 `.waveform-recording`、播放时两侧 `.waveform-playing` 同时出现。

### 2.4 真实数据与“不伪造”

- Provider 卡片同时显示来自后端的**配置状态**（Qwen：配置完整 / 离线 BLOCKED）与**当前会话连接状态**（有活动 Qwen 会话时“会话已连接”，否则“未连接”）。仅配置完整不会被显示为已连接。
- 分析洞察的“总对话轮次、平均响应时间、首文本响应、首音频响应”只从后端 assistant conversation entry 的 `metadata.metrics` 计算；没有样本时显示“—”。
- 当前后端未暴露设备 RTT，因此“设备通信延迟”显示“—”，并显示真实的最近心跳年龄作为对照，不伪造延迟。
- 如果服务商未返回用户转写文本，对话中显示“语音输入已提交”胶囊，并注明“服务端未返回逐字转写”或“模拟模式不进行语音识别”；**不伪造用户所说的字幕**。
- MockProvider 继续带“模拟”标签，并明确显示“不进行语音识别”“模拟模式”等字样。

## 3. 组件结构

`useCompanion` 未修改；新增和改写的组件都只负责展示和局部 UI 交互。

| 文件 | 职责 |
|---|---|
| `web/src/App.tsx` | 组合布局、状态文案、错误/通知横幅、锚点导航和动效偏好 |
| `components/AppHeader.tsx` | 顶部品牌、说明、WebSocket/设备/会话状态标签 |
| `components/SidebarNavigation.tsx` | 六个真实分区的锚点导航与运行时信息 |
| `components/VoiceInteractionHero.tsx` | 欢迎语、大号 PTT 按钮、状态行、开始/结束会话；保留原 PTT 事件 |
| `components/AudioWaveform.tsx` | 与真实录音/播放状态联动的装饰声场 |
| `components/DeviceStatusCard.tsx` | 设备名称、ID、在线状态、音频/会话状态、最近心跳 |
| `components/ProviderStatusCard.tsx` | Provider 配置/连接状态、当前会话标记、Provider 选择器、Mock 降级提示 |
| `components/SessionStatusCard.tsx` | 当前会话、Provider、已完成轮次、交互状态、设备心跳 |
| `components/AnalyticsCards.tsx` | 由真实遥测计算的五个分析指标 |
| `components/ConversationPanel.tsx` | 对话时间线、轮次、语音输入提交占位、流式字幕 |
| `components/DebugPanel.tsx` | 可折叠的 Session/采集/播放/首响应/错误调试信息 |
| `components/SettingsCard.tsx` | 减少动效开关与真实音频/协议参数说明 |
| `components/Icons.tsx` | 内联 SVG 图标与 Microduck 渐变 Logo |
| `lib/voiceStatus.ts` / `lib/metrics.ts` / `lib/format.ts` | 状态文案、真实遥测聚合、显示格式化 |

## 4. 修改文件列表

### 4.1 生产代码与测试

新增：

- `web/src/components/Icons.tsx`
- `web/src/components/AppHeader.tsx`
- `web/src/components/SidebarNavigation.tsx`
- `web/src/components/AudioWaveform.tsx`
- `web/src/components/VoiceInteractionHero.tsx`
- `web/src/components/DeviceStatusCard.tsx`
- `web/src/components/ProviderStatusCard.tsx`
- `web/src/components/SessionStatusCard.tsx`
- `web/src/components/AnalyticsCards.tsx`
- `web/src/components/ConversationPanel.tsx`
- `web/src/components/DebugPanel.tsx`
- `web/src/components/SettingsCard.tsx`
- `web/src/lib/format.ts`
- `web/src/lib/voiceStatus.ts`
- `web/src/lib/metrics.ts`
- `tests/integration/web_ui_e2e.py`

修改：

- `web/src/App.tsx` — 重组为组件化 Dashboard
- `web/src/styles.css` — 全新视觉规范、玻璃质感、响应式与 reduced-motion
- `web/index.html` — 页面标题
- `web/src/types/protocol.ts` — 仅新增本地 `TurnTiming` / `TurnMetrics` 类型声明，不改线协议
- `tests/integration/web_e2e.py` — 显式选择 Provider（默认 Mock），避免受部署默认 Qwen 影响
- `tests/integration/README.md` — 补充 `web_ui_e2e.py` 和新命令

### 4.2 证据与报告

- 升级前：`docs/evidence/ui0-before.png`、`ui0-before.json`
- 新版 Chrome 验收截图：`docs/evidence/ui-01-overview.png` 至 `ui-09-mobile.png`
- 新版浏览器验收 JSON：`docs/evidence/ui-upgrade-e2e.json`
- 旧 M1 Chrome 回归（显式 Mock）：`docs/evidence/ui-regression/`
- 本报告：`docs/UI_Upgrade_Report.md`

### 4.3 明确未修改

- 未修改 `backend/` 中任何代码/API/Provider/模型配置。
- 未修改 `device/` 或 Audio Bridge。
- 未修改 `shared/protocol.md`、WebSocket 消息格式。
- 未修改 `web/src/hooks/useCompanion.ts` 的 PTT 状态机、重连逻辑或事件映射。
- 未操作机器人固件、舵机/运动服务、ALSA 混音器，也未停止/重启原系统服务。

## 5. API 和 WebSocket 兼容情况

- 未新增、删除或修改任何 HTTP API、WebSocket 端点或消息类型。
- 继续消费：`ui.welcome`、`device.status`、`session.started`、`session.state`、`session.stopped`、`audio.capture.ready`、`transcript.partial`、`transcript.final`、`response.text.delta`、`response.completed`、`conversation.entry`、`error`、`system.notice`。
- 继续发送：`ui.hello`、`ptt.start`、`ptt.stop`、`session.start`、`session.stop`。
- Provider 选择仍走现有 `session.start` / `ptt.start` 的 provider 字段和既有选择器逻辑。
- PTT 事件绑定整体搬到 `VoiceInteractionHero`，但保留了指针按下/松开/取消/丢失捕获、键盘 Space/Enter、失焦、右键阻止等原有行为；`useCompanion` 中的窗口失焦、页面隐藏停止录音和重连逻辑未改。唯一的额外交互细节是 pointerdown 时让按钮获得焦点，使鼠标操作后“按住空格”可直接使用；不改变音频状态。
- 旧布局使用的关键选择器和文本（`.pills`、`.pill`、`.status-line`、`.ptt-button`、`.ptt-main`、`.entry-assistant`、`.provider-row`、`.provider-picker`、`.provider-warning`）保留，旧 Chrome 回归仍可通过。
- `ui.hello received` 这条握手回执由 UI 过滤，不再作为可见通知；其他真实 `system.notice` 仍显示。

## 6. 测试结果

### 6.1 构建与类型检查

2026-12-18 在 `web/` 执行：

```powershell
pnpm build
```

结果：退出码 0；`tsc --noEmit` 通过；Vite 8.4.4 生成 `dist`（约 31.4 KB CSS、约 260.8 KB JS）。

### 6.2 新版 Chrome 验收

命令：

```powershell
python tests\integration\web_ui_e2e.py
```

环境：已安装 Google Chrome 158.0.8127.108（Playwright 驱动，headless）、后端 `http://127.0.0.1:8000/`、Microduck Audio Bridge 在线、真实设备。结果（详见 `docs/evidence/ui-upgrade-e2e.json`）：

- **32 / 32 项检查为 true**，`failed: false`，无页面 JS 错误；有意模拟离线前无控制台错误。
- 页面加载、WebSocket 连接、Microduck 在线、欢迎语、6 个导航锚点均通过。
- Provider 初始状态：QwenRealtime 默认、配置完整、未连接（没有仅因配置就显示“会话已连接”）；MockProvider 带“模拟”标签。
- 点击“开始会话”后，真实 Qwen 会话建立：UI 显示“会话已连接”，后端 API 同时显示 `active=true, provider=qwen, state=IDLE`；会话期间 Provider 选择器锁定；点击“结束会话”后 API 显示 `active=false`。
- Provider 选项在 Qwen/Mock 间切换成功。
- 鼠标 PTT：ready 842.4 ms，按住 1650.6 ms；录音/播放时两侧声场分别出现 `.waveform-recording` / `.waveform-playing`；Mock 回答写入对话，真实 Microduck 播放 3.603 s，API `last_turn` 有声学播放时长与首文本/首音频指标。
- 空格 PTT：ready 827.0 ms，按住 1634.0 ms；第二条 Mock 回答写入对话。
- 分析指标从真实会话元数据计算：第一轮后显示 1 轮、4.14 s、153 ms、251 ms；第二轮后显示 2 轮、4.15 s、153 ms、250 ms；“设备通信延迟”为“—”（后端未暴露 RTT）。
- 对话中每个 Mock 轮次都显示“语音输入已提交”占位，没有伪造用户转写字幕。
- 调试区原生 details 可展开，显示 Session ID、采集/播放、首响应、设备心跳和最近错误。
- 结束会话后，顶部会话标签为“已结束”，会话卡片为“已结束”，Hero 状态为“会话已结束”；后端会话为 inactive。
- 断线测试：先让浏览器离线，再关闭页面现有 WebSocket（测试脚本注入，不改生产代码）；UI 显示“WebSocket：已断开”和“控制台连接已断开，正在重连…”。恢复在线后 WebSocket 重新连接，Microduck 仍在线。
- 390×844 移动端页面：`scrollWidth=390`、`innerWidth=390`，无横向溢出。

### 6.3 现有 M1 浏览器回归

原有 `web_e2e.py` 需要针对当前默认 Provider（QwenRealtime）显式选择 Mock；已增加 `--provider` 参数（默认 `mock`），并用新证据目录运行：

```powershell
python tests\integration\web_e2e.py --provider mock --evidence-dir docs\evidence\ui-regression
```

结果：退出码 0；`provider=mock`；鼠标轮次 1 条 assistant entry、空格轮次后 2 条；控制台错误 0、页面错误 0。证据：`docs/evidence/ui-regression/m1-web-e2e.json`（以及该目录下三张回归截图）。

> 说明：仓库没有前端单元测试框架，`web/package.json` 只有 `dev`、`build`、`preview` 脚本。因此“现有前端测试”以现有浏览器回归脚本为准，已做上述适配并验证通过。

### 6.4 其他检查

- 本机 `scripts/check_no_secrets_leak.py` 扩展为同时扫描设备 Token、DashScope Key、Qwen Workspace，扫描 198 个文件，结果 `files_scanned_ok`（不打印任何密钥值）。
- 测试结束后已确认后端会话为 inactive、设备在线、默认 Provider=qwen；验收过程中为确定性播放使用了 MockProvider，真实设备实际播放了 Mock 音频。

## 7. Chrome 页面截图

| 画面 | 截图 |
|---|---|
| 初始总览（Qwen 默认、配置完整但未连接） | ![总览](evidence/ui-01-overview.png) |
| 真实 Qwen 会话已连接 | ![Qwen 已连接](evidence/ui-02-qwen-connected.png) |
| 对话与真实遥测（Mock 双轮设备回归） | ![对话](evidence/ui-03-conversation-view.png) |
| 会话结束状态 | ![会话结束](evidence/ui-06-session-ended.png) |
| 断线状态 | ![断线](evidence/ui-07-disconnected.png) |
| 移动端 390 px | ![移动端](evidence/ui-09-mobile.png) |

更多证据截图：`ui-03-conversation-full.png`、`ui-04-debug-open.png`、`ui-05-conversation-two-turns.png`、`ui-08-reconnected.png`。升级前截图见 `ui0-before.png`。

## 8. 已知问题与限制

1. **没有获得参考效果图和真实 Microduck 产品图。** 工作区及可访问的图片目录中未发现对应文件；当前按文字规范实现，设备卡片使用抽象 Audio Bridge 图标，没有伪造硬件外形或产品渲染图。提供这两个素材后可以再做一轮贴近参考图的视觉精修。
2. **设备通信延迟没有真实 RTT 数据。** 现有后端不暴露设备端往返时延；分析卡显示“—”，并在副文案中显示最近心跳年龄。若要真实 RTT 或实时音频振幅，需要新增后端只读遥测接口，属于后续需审批的后端变更；本次没有改。
3. **Qwen“连接状态”不是独立云端健康探针。** UI 只能根据既有后端状态显示：配置是否完整，以及当前是否存在已建立的 Qwen 会话。没有会话时显示“未连接”，即使云端服务本身可能可达；没有自动在后台探测云端。
4. **声场不是实时振幅。** 当前后端没有把逐帧 RMS 推送到 Web UI，因此波形只做真实录音/播放状态联动，并在界面明确标注；不伪装成实时音频电平。
5. **用户语音转写。** 已验证的 Qwen 响应中用户 ASR 转写可能缺失；UI 在这种情况下显示真实的“语音输入已提交”占位并注明原因，不填造用户字幕。若后续 Provider 返回 `transcript.partial/final`，对话组件会正常显示用户文字。
6. **PTT 取消路径。** `pointercancel`、`lostpointercapture`、按钮失焦、窗口失焦和页面隐藏的停止逻辑在组件拆分中保持原样（取消/失焦/可见性监听主要在未改动的 `useCompanion`）；本次自动验收覆盖了正常鼠标与 Space 路径，未单独自动化模拟取消事件。
7. **本次 UI 验收的 PTT 确定性轮次使用 MockProvider**，以可靠验证鼠标/Space、真实设备播放、字幕、遥测和结束会话；真实 Qwen 在本轮 UI 验收中验证了配置状态、Provider 选择以及真实会话建立/结束，没有在这一次自动脚本里完成新的 Qwen 语音问答轮次。
8. **空格键需要焦点在 PTT 按钮上**（沿用原 M1 交互）。为便于鼠标操作后继续键盘使用，pointerdown 会让按钮获得焦点；没有新增全局空格热键，避免与页面滚动或表单输入冲突。
9. **历史状态文字。** `AGENTS.md`、M1.1 报告中关于“本地无 Qwen 凭据 / Qwen BLOCKED”的文字属于凭据配置前的历史记录，本次 UI 升级任务未改写 M1.1 验证报告；当前运行环境已配置凭据（本次只读取状态，不输出任何密钥值）。

## 9. 后续优化建议

1. 提供设计参考图和真实产品图/模型渲染图，用于替换抽象设备图并进一步贴合参考视觉。
2. 如需“设备通信延迟”和真实振幅声场，申请增加后端只读遥测接口（设备 RTT、实时 RMS），再更新 UI；不要把代理值伪装成 RTT。
3. 补充基于浏览器自动化的 PTT 取消事件回归（`pointercancel`、窗口失焦、页面隐藏）以及真实 Qwen 语音轮次的 UI 验收；本次已有正常鼠标/Space/真实设备播放的完整回归。
4. 在候选人机演示环境中实际运行 60–120 分钟稳定性、Wi-Fi 短断和 Qwen 异常重连；这类测试属于 M1.1 可靠性验证，本次 UI 任务未重复执行。
5. 增加视觉回归（截图对比）和多分辨率截图基线；如需在 CI 中运行，可复用 `tests/integration/web_ui_e2e.py` 的断言结构。
6. 当前 M1.1 真实验证文档仍保留历史 BLOCKED 描述和 20 轮人工语音记录缺口，可在下一次 M1.1 收尾任务中统一更新，避免与当前运行环境文档不一致。

## 10. Git、启动与访问方式

```powershell
# 分支 / 提交
git branch --show-current
# feat/ces-neon-dashboard
git log --oneline -3
# 基线 5ce50c9，随后是实现提交 a6ee641 与本报告提交

# 前端构建（FastAPI 从 web/dist 提供页面）
cd web
pnpm build

# 后端（已有 venv；从 backend 目录启动）
cd ..\backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 浏览器访问
http://127.0.0.1:8000/
```

- 当前运行中的后端与 Microduck Audio Bridge 未因本次 UI 升级而重启或修改配置；验收结束后已停止遗留测试会话。
- 本地 `backend/.env` 中的 Qwen 凭据保持 ignored 状态，不在本报告、截图、日志或 Git 提交中；页面只显示来自后端的 Provider 配置/会话状态，不接触密钥。
- 访问后若浏览器缓存了旧页面，请刷新一次；当前页面由后端从 `web/dist` 提供。
