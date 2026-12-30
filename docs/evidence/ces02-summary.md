# CES-02 测试与 Qwen smoke 证据刷新

- 执行时间：2026-12-18 18:15–18:17（Asia/Shanghai）
- 分支/HEAD：`feat/ces-neon-dashboard` / `7aebbb7c72009043fee9ade6675c31898add69b9`
- 范围：重新运行当前 HEAD 的后端测试、设备 DSP 单元测试、前端构建，以及当前 Provider 的真实 Qwen 北京 flash API smoke。
- 约束：未修改源代码、配置或既有测试；未在设备上执行 PTT；未进行 10 中文 + 10 英文人工验收；未重启/修改任何服务。真实 Qwen smoke 只使用 API，不连接 Microduck。
- 环境：Windows 11 本机；后端 venv Python 3.12.10；Node `v24.19.0`；pnpm `11.7.0`。设备 DSP 单测使用本机 Python 3.12.10 运行（按仓库约定可在笔记本或设备运行），不是硬件实测。

## 1. 自动化测试与构建

| 项目 | 命令（工作目录） | 结果 | 原始证据 |
|---|---|---|---|
| 后端测试 | `backend\.venv\Scripts\python.exe -m pytest -q`（`backend/`） | **31 passed**, 1 warning, 4.10 s | `docs/evidence/ces02-backend-pytest.txt` |
| 设备 DSP 单测 | `python -m unittest discover -s tests -v`（`device/`） | **Ran 10 tests, OK**, 0.101 s | `docs/evidence/ces02-device-tests.txt` |
| 前端构建/typecheck | `pnpm build`（`web/`，脚本 `tsc --noEmit && vite build`） | **通过**；32 modules；Vite built in 188 ms | `docs/evidence/ces02-web-build.txt` |

- 后端唯一 warning 为 `StarletteDeprecationWarning`（`httpx` 与 Starlette `TestClient` 的兼容性提示），不是测试失败。
- 当前 HEAD 的 31 项后端测试现在有实际的 31-passed 证据，补上了审计报告中“31 个测试定义但仅 30-passed 存档”的缺口。
- 前端构建成功；`web/dist` 是生成物且被 Git 忽略。
- 上述测试、构建和两次 Qwen smoke 的进程退出码均为 0。

## 2. 真实 Qwen smoke（北京 `qwen-audio-3.1-realtime-flash`）

| 项目 | 中文 smoke | 英文 smoke |
|---|---|---|
| 状态 / 错误 | `COMPLETED` / `error=null` | `COMPLETED` / `error=null` |
| 记录时间 | `2026-12-18T18:16:17+08:00` | `2026-12-18T18:16:27+08:00` |
| 网络请求 | `network_attempted=true` | `network_attempted=true` |
| 握手 | status=ok；connect 1171.1 ms；start_session 299.8 ms；session.created/updated 均观察到 | status=ok；connect 1112.0 ms；start_session 257.1 ms；session.created/updated 均观察到 |
| 响应文本 | “你好呀，我是小云，一个声音甜美、喜欢像朋友一样和你聊天的智能助手。” | “Hi, I'm Xiao Yun, a friendly AI assistant here to help you with whatever you need.” |
| 音频 | 6.24 s；299,520 B；312 chunks（平均 960 B） | 4.64 s；222,720 B；232 chunks（平均 960 B） |
| 时延 | first_text 186.4 ms；first_audio 694.9 ms | first_text 186.4 ms；first_audio 907.0 ms |
| 完成 | `response.completed=true`；`late_events_after_completed=[]` | `response.completed=true`；`late_events_after_completed=[]` |
| 事件类型 | 334 个事件；仅 `response.audio.chunk`、`response.text.delta`、`response.completed` | 253 个事件；仅相同三类 |
| 用户输入转写事件 | 0 | 0 |
| 原始证据 | `docs/evidence/ces02-qwen-smoke-zh.json`、`ces02-qwen-smoke-zh-run.txt` | `docs/evidence/ces02-qwen-smoke-en.json`、`ces02-qwen-smoke-en-run.txt` |

### 本项结论

- 当前 HEAD 的 Qwen Provider 已能在真实云端完成连接、握手、文本/音频事件和 `response.completed`；两次 smoke 均正常退出。
- 两次真实 smoke 的 `audio_chunks` 与 `audio_bytes` 比值均为 960 B（299520/312 = 960；222720/232 = 960），与当前 960-B 输出重分块实现一致；这比修复前的 11:55 证据更新。
- 两次 smoke 仍未观察到用户输入转写事件（0 个 input transcription events），与审计时的观察一致。
- smoke 只验证 API 链路；脚本仍标记 `manual_quality_review_required=true`。用户输入内容理解、真实设备麦克风/扬声器、真实 UI PTT、10+10 多轮与稳定性未被本次 CES-02 验证。

## 3. 工作树与未涵盖项

- 本次没有修改代码、配置、服务或设备；新增的文件为本次测试/构建/smoke 原始输出和本摘要（以及审计阶段已生成的 `docs/Engineering_Readiness_Audit.md`）。
- 未运行：真实设备 PTT、真实 Qwen 10 中文 + 10 英文验收、Qwen 60–120 分钟稳定性、真实 Wi-Fi 断连、设备重启恢复、Qwen 错误/限流/认证失败测试、输入转写根因测试。
- 这些项目仍按审计报告的 CES-01、CES-03/04/05/06/07/08 等 Backlog 处理。
