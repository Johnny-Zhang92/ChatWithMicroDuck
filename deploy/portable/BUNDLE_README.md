# Microduck Voice 便携版

这是一个 Windows x64 的便携文件夹：后端、前端、Python 运行时和依赖都在里面，目标笔记本**不需要安装 Python 或 Node**。双击 `start.bat` 即可。

## 1. 启动

1. 双击 `start.bat`。会打开一个控制台，几秒后浏览器自动打开 `http://127.0.0.1:8000/`。
2. 关闭控制台即停止后端。端口固定为 TCP 8000。
3. 如果 `backend\.env` 缺失，程序会提示；把 `backend\.env.example` 复制为 `backend\.env`，填好 API Key、Workspace 和设备 Token，或把 `AI_PROVIDER` 设为 `mock` 先跑模拟模式。

## 2. 文件夹内容

```text
backend\         FastAPI 后端、assets、.env
web\dist\        已构建的前端
runtime\python\  嵌入式 Python 3.12 + 第三方依赖
device\          设备端 audio_bridge 参考代码（笔记本不运行它）
shared\          设备/后端协议
start.bat        启动后端并打开浏览器
allow_firewall.bat / .ps1  放行鸭子访问本机 8000（需管理员）
update_duck_url.ps1        可选：通过 SSH 把鸭子的 server.url 改成本机
```

## 3. 第一次换到另一台笔记本

鸭子主动连接笔记本的 `ws://<笔记本IP>:8000/ws/device`，所以换机时**鸭子端要改一次**。

1. 确认新笔记本和鸭子在同一可信局域网（或能互通）。
2. 在新笔记本上打开 `cmd`，执行：

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\update_duck_url.ps1 -DuckIp <鸭子IP>
   ```

   脚本会读当前笔记本 IP，修改鸭子上的 `server.url`，并保留原 Token（不会打印 Token）。默认鸭子路径是 `/home/radxa/microduck-ai-companion/device/config/config.yaml`，可通过 `-RemoteConfig`、`-LaptopIp`、`-SshKey` 调整。
   如果不想用脚本，手动把该文件里的 `server.url` 改成 `ws://<笔记本IP>:8000/ws/device`，然后重启鸭子上的 `audio_bridge`。
3. 在鸭子终端（SSH）启动 bridge：

   ```bash
   cd /home/radxa/microduck-ai-companion/device
   python3 -u -m audio_bridge.main --config /home/radxa/microduck-ai-companion/device/config/config.yaml
   ```

   看到 `connected to ws://...` 且页面显示设备在线即成功。设备端不需要安装新依赖（标准库 + 已有 PyYAML）。
4. 在新笔记本上放行 TCP 8000 入站。右键 `allow_firewall.bat` → **以管理员身份运行**；脚本默认只允许 `10.89.136.4` 访问本机 8000。鸭子 IP 变了就改脚本参数或重新运行。
5. 如果 Windows 发出的防火墙提示，选择允许。网络位置需为“专用/Private”（脚本只对 Private 生效；公用网络会被规则挡住）。

> 其他笔记本各自运行一个后端时，**同一时刻鸭子只会连一个 server.url**。每换一台笔记本，需要重新执行第 2 步（或给演示笔记本固定 IP / 用固定主机名）。如果只是让多台笔记本使用同一个后端，更好的做法是：一台机器常开后端，其他笔记本只打开 `http://<后端IP>:8000/`，并放行它们访问 8000。

## 4. 语音和网络

- 真实语音识别/回答走阿里云 Qwen Realtime，需要新笔记本能上网（或配置代理）并携带 `backend\.env` 里的 Key/Workspace。
- 没有网络时可把 `AI_PROVIDER=mock`，只能验证 PTT、音频链路和界面，**不是真实语音识别**。
- `MICRODUCK_DEVICE_TOKEN` 必须和鸭子 `auth.token` 一致，两边都由原始部署环境保留；本包不打印 Token。

## 5. 安全注意

- 如果 `backend\.env` 在文件夹里，它包含真实 API Key 和设备 Token。**不要上传 GitHub、网盘公共链接或发到群里**。
- 本文件夹默认给内部迁移使用；要对外分发，请使用不含 `.env` 的版本，并让使用者在第一次运行时自己填。
- 本包是 Windows x64；macOS/Linux 不能直接使用，需要各自重新构建。

## 6. 排查

| 现象 | 检查 |
|---|---|
| 浏览器打不开 | 控制台里的 uvicorn 是否正常启动；端口 8000 是否被别的程序占用 |
| 页面正常但设备离线 | 鸭子 `server.url` 是否是当前笔记本 IP；鸭子 `audio_bridge` 是否在跑；笔记本防火墙是否放行了 TCP 8000 |
| Qwen 不可用 | 新笔记本能否访问阿里云；`.env` 的 Key/Workspace/Region/Model 是否正确；先用 mock 验证界面 |
| 连上但没声音 | 检查鸭子 `duck-echo` 是否待机、AIC3104 是否被别的进程占用；设备端日志 |
| 文件夹移动后打不开 | 保持整个文件夹结构，不要只拷 `start.bat`；不要单独移动 `runtime\python` |

## 7. 来源

构建脚本：`microduck-ai-companion/deploy/portable/build.ps1`。
源码仓库：<https://github.com/Johnny-Zhang92/ChatWithMicroDuck>。
