# Microduck AI Companion — M0 硬件、音频与网络可行性验证报告

**报告版本**：V1.0（实测报告）
**测试日期**：2026-12-17（Asia/Shanghai，UTC+8）
**测试对象**：Microduck 飞特 HD-1910（Radxa ZERO 3W / RK3566）+ 外接 Windows 笔记本
**结论摘要**：**需要解决少量问题后开发**。机器鸭自身麦克风采集、自身扬声器播放、PCM 链路和局域网双向通信均已实测通过；**云端 Qwen Realtime 的认证握手、会话创建、文本/音频事件尚未验证（BLOCKED：无 API Key / Workspace）**，且当前物理网络位于中国校园网，所谓“美国网络环境”仅为笔记本本机系统代理的美国出口，**不是真实美国现场网络**。

---

## 1. 测试环境

### 1.1 设备与软件

| 项目 | 实测值 | 证据 |
|---|---|---|
| 主机名 | `duck-0fb4` | `M0验证/raw/M0A-device-probe-1110.txt` |
| 硬件 | Microduck 飞特 HD-1910；设备树 model = `Radxa ZERO 3`，Armbian `BOARD=radxa-zero3`，`BOARDFAMILY=rk35xx` | `M0A-device-probe-1110.txt`、`M0-final-state-1550.txt` |
| 内核 | `Linux duck-0fb4 6.1.115-vendor-rk35xx #1 SMP Fri Jan 16 11:40:29 UTC 2026 aarch64` | 同上 |
| OS | Armbian 26.2.1 trixie / Debian GNU/Linux 13.3 | 同上 |
| CPU / 内存 | Cortex-A55 ×4（最高 1.8 GHz）；内存 1.9 GiB + Swap 983 MiB | 同上 |
| 磁盘 | SD 卡 `/dev/mmcblk1p1` 29G，已用约 2.8G，可用 26G；`/tmp` 为 tmpfs 984M | 同上 |
| 音频芯片 | TLV320AIC3104（ALSA card 1，名字 `aic3104`）；card 0 为 `rockchiphdmi0` | 同上 |
| 软件版本 | `/opt/microduck/software/current -> releases/2026.11.30`；duck-echo 运行目录 `/opt/microduck/software/releases/2026.11.30`；Vosk 模型 `vosk-model-small-cn-0.22` | 同上、`raw/device-src-duck_echo.py` |
| 设备 Python | Python 3.13.5；无 `numpy`、`websockets`、`dashscope` 包 | 期间只读探测输出 |
| 笔记本 | Windows；Python 3.12.10；`websockets 17.4`、`websocket-client 1.9.2`；**未安装 `dashscope`** | 本机检查 |

### 1.2 测试时间与网络环境（中途环境变更，务必注意）

本次测试跨两个网络环境，期间由用户在 11:30 左右及 14:34 左右两次主动重启设备（不是测试操作），12:05 左右用户把手柄接管并离开原网络：

| 阶段 | 时间（CST） | 设备侧网络 | 笔记本侧网络 | 完成的测试 |
|---|---|---|---|---|
| 阶段 1 | 11:06–11:54 | Wi‑Fi 连接手机热点 `荣耀Magic7`，`10.89.136.4/24`，网关 `10.89.136.171` | 同一热点，`10.89.136.207/24` | M0‑A、M0‑B、M0‑C、M0‑D |
| 中断 | 12:05 左右 | 设备失联/随后重启并搬动 | — | 早期一次 100 包 ping 尝试受“用户接管+重启+搬动”干扰（丢包 36%、SSH 超时），**不用于网络质量结论** |
| 阶段 2 | 14:49–15:53 | 学校路由器 `MERCURY_98CE`，Wi‑Fi `wlan0`，`192.168.1.111/24`，网关 `192.168.1.1` | 有线以太网 `192.168.1.110/24`，网关 `192.168.1.1`（另有一个已断开但残留 10.42.0.12 地址的 WLAN 接口，未使用） | M0‑E、M0‑F、M0‑G，以及最终状态复核 |

> 结论按**最终阶段 2 的网络**给出；阶段 1 的音频结论与网络环境无关，在阶段 2 的 M0‑G 中再次复测了采集与播放成功（`arecord rc=0`、`aplay rc=0`），状态一致。

### 1.3 安全约束执行情况

| 约束 | 执行情况 |
|---|---|
| 不重刷镜像、不升级固件、不改舵机标定 | 未执行任何写入型系统操作 |
| 不执行机器人运动指令、不改 robotd/padd/mediad 配置 | 未调用任何运动/配置接口；只读查看 unit 文件与源码 |
| 不擅自停止 duck-echo，不杀进程，不改 systemd enable 状态 | **未停止/启动/重启任何服务**；duck-echo 全程 `active`、`NRestarts=0` |
| 不改防火墙/不暴露端口到公网（设备侧） | 设备侧未做任何防火墙/端口修改 |
| 不泄露 API Key/密码/Token | 未打印任何密钥；日志中无认证头 |
| 不上传音频到第三方 | 未上传任何音频；M0‑F 仅做无认证握手探测 |
| 临时文件放 `/tmp/microduck-m0/` | 设备侧所有产物均在 `/tmp/microduck-m0/`；本机产物在 `M0验证/` |
| 需要停服务/改配置前先申请 | 未因此类原因停服务；**唯一系统改动**是经用户批准后在本机 Windows 临时添加的入站防火墙规则 `Microduck-M0-TCP-Temp`（TCP 18080–18081，来源 192.168.1.111，Private）。按用户选择，**该规则尚未删除，由用户自行清理**（见 §1.4） |

### 1.4 遗留项（本机）

- 临时防火墙规则 **仍存在**：`Microduck-M0-TCP-Temp`（Allow，TCP 18080–18081，Remote 192.168.1.111，Profile Private）。用户明确表示“暂不删除，我自己处理”。管理员 PowerShell 执行以下命令即可删除并校验：
  ```powershell
  & 'E:\OneDrive\欣旺达\11.MICRODUCK\M0验证\scripts\fw_remove_temp.ps1'
  ```
- 本机临时 echo 服务进程已全部停止，18080/18081 端口已确认关闭。

---

## 2. ALSA 音频设备检查

### 2.1 设备列表（按实际名称，不硬编码编号）

`/proc/asound/cards`（11:06 与重启后复核一致）：

```
 0 [rockchiphdmi0  ]: simple-card - rockchip-hdmi0    (HDMI 音频，播放)
 1 [aic3104        ]: simple-card - aic3104           (AIC3104，采集+播放)
```

`/proc/asound/pcm` 关键行：

```
01-00: fe430000.i2s-tlv320aic3x-hifi ... : playback 1 : capture 1
```

`arecord -l`：仅 `card 1: aic3104 [aic3104], device 0`，名称 `fe430000.i2s-tlv320aic3x-hifi tlv320aic3x-hifi-0`，`Subdevices: 1/1`。
`aplay -l`：`card 0: rockchiphdmi0` 与 `card 1: aic3104 ... device 0`，`Subdevices: 1/1`。

- 实际使用的设备：**`plughw:CARD=aic3104,DEV=0`**（duck-echo 与本次测试相同）；底层裸设备为 `hw:CARD=aic3104,DEV=0`。
- `arecord -L` / `aplay -L` 中 `aic3104` 还提供 `default`、`sysdefault`、`dsnoop`（采集）/`dmix`（播放）插件；但本次未使用 dmix/dsnoop，duck-echo 也直接使用 `plughw`。系统无 `/etc/asound.conf`，`/home/radxa/.asoundrc` 不存在。
- `dmesg` 未检查；内核模块 `snd_soc_tlv320aic3x`、`snd_soc_tlv320aic3x_i2c` 已加载。

### 2.2 支持的 PCM 参数（`--dump-hw-params` 实测）

| 方向 | FORMAT（裸 hw） | 声道（裸 hw） | 采样率 | 说明 |
|---|---|---|---|---|
| 采集 (capture) | `S16_LE`、`S24_LE`、`S32_LE` | 固定 2 | 8000–96000 Hz | `plughw` 可做格式/声道/采样率转换 |
| 播放 (playback) | `S16_LE`、`S24_LE`、`S32_LE` | 固定 2 | 8000–96000 Hz | 同上 |

- 本次录音实际参数：`S16_LE`、2 声道、48000 Hz、`RW_INTERLEAVED`、period 6000 frames（125 ms）、buffer 24000 frames。
- 本次播放实际参数：`24 kHz / 单声道 / S16_LE / 1.0 s` 的 WAV 经 `plughw` 播放成功（`aplay rc=0`），说明 `plughw` 的格式/声道转换可用。

### 2.3 混音器与通道路由（`amixer` 只读检查）

**采集/麦克风路径**

| 控件 | 实测值 | 说明 |
|---|---|---|
| `Right PGA Mixer Mic3R Switch` | `on` | 板载麦克风接入右 PGA |
| `Left/Right PGA Mixer Mic3L / Line1L / Line1R / Line2L / Line2R` 等 | `off` | 未接入左声道或其他输入 |
| `PGA Capture Switch` | `on,on` | ADC PGA 使能 |
| `PGA Capture Volume` | `60,60`（30 dB，步进 0.5dB） | 麦克风增益 |
| `AGC Switch` | `off,off` | 自动增益关闭 |
| `ADC HPF Cut-off` | `Disabled` | 高通关闭 |
| `Left/Right DAC Mux` | `DAC_L1`/`DAC_R1` | 播放入 DAC |

因此：**板载麦克风只进入右声道，芯片输出为 2 声道，但左声道无输入，实测左声道全 0**。这与 duck-echo 使用 `--channel 1`（取右声道）一致。

**播放/扬声器路径**

| 控件 | 实测值 | 说明 |
|---|---|---|
| `PCM Playback Volume` | `127,127`（0 dB，最大 127） | 数字 PCM 音量已到底 |
| `Line DAC Playback Volume` | `118,118`（0 dB） | 线路 DAC 输出 |
| `Line Playback Switch` | `on,on` | 扬声器功放所在线路输出使能 |
| `Line Playback Volume` | `9,9`（0..9 dB，最大） | 线路输出级增益已到最大 |
| `Left HP Mixer DACL1 Switch` / `Right HP Mixer DACR1 Switch` | `on` / `on` | 耳机/输出混音器使能 |
| `Output Driver Power-On time` | `0us` | 默认启动延迟 0 |
| `Output Driver Ramp-up step` | `0ms` | |

系统音量已经固定在较高水平，因此本次用**文件幅度**控制测试音量（峰值 -16.48 dBFS）。未修改任何混音器控件。

### 2.4 音频设备占用情况（关键）

- 通过扫描 `/proc/[0-9]*/fd/*` 的 `readlink` 检查 `/dev/snd/*`：在整个测试的“待机检查”时刻**没有任何进程打开 `/dev/snd` 设备**；`/proc/asound/card1/pcm0c/sub0/status`、`pcm0p/sub0/status` 均为 `closed`。
- `fuser`、`lsof` 命令在设备上**未安装**，所以改用 `/proc` 扫描；无法提供 `fuser -v/lsof` 原始输出。
- `duck-echo`：`active`，启动时间 11:00:06（阶段 1）/ 重启后重新启动，`NRestarts=0`；控制 socket 查询状态：
  ```json
  {"listening": false, "music": false, "microphone_source": "onboard",
   "voice_ready": true, "echo": false, "denoise": "high", "error": null}
  ```
  即**当前处于待机，未打开麦克风或扬声器**。其实现中只在 `listening`（或音乐互动）为真时启动 `arecord`/`aplay` 子进程；见 `M0验证/raw/device-src-duck_echo.py`：
  - 采集：`arecord -q -D plughw:CARD=aic3104,DEV=0 -t raw -f S16_LE -c 2 -r 48000 -d 10`
  - 播放：`aplay -q -D plughw:CARD=aic3104,DEV=0 -t raw -f S16_LE -c 2 -r 60000`（`pitch=1.25`）
- `mediad`：`active`（`/opt/robot/feetech-ft5-r5/mediad`，约 70 MB RSS），当前**没有打开任何 /dev/snd 节点**。它是摄像头/WebRTC 网关；其 WebRTC 音频在本次 M0 中没有客户端连接，是否有活动会话时占用音频**未测试**。
- `robotd`：`active`（root，PID 933/937）。其下有 `[aplay] <defunct>` 僵尸子进程，说明 robotd 会通过 `aplay` 播放机器人提示音（`robot.sound` 一类），但当前未持有设备。
- `padd`、`microduck-studio`、`tofd`、`configd`：均 `active`，不持有音频设备。
- **独占性**：裸 `plughw` 打开时第二路 `arecord`/`aplay` 返回 `Device or resource busy`（见 §5）；ALSA 配置中虽列出 `dmix:CARD=aic3104`、`dsnoop:CARD=aic3104` 插件，但本次未验证共享插件，duck-echo 也不使用它们。结论是当前所有相关服务/直接打开方式都按**独占设备**使用。
- **可控暂停/恢复接口**：duck-echo 提供 Unix socket `/run/duck-echo/control.sock`（仅 radxa 可访问，0600），支持 JSON 请求：
  - `{"method":"status"}` → 状态；
  - `{"method":"microphone","source":"onboard|external|both"}` → 麦克风输入源；
  - `{"method":"set","listening":false|true,"music":false|true,"echo":false|true,"denoise":"off|low|medium|high"}`。
  源码 `audio_control.py` 中 `listening=false` 会调用 `self.audio.stop(play=False, announce=True)`，`listening=true` 会 `self.audio.start()`。**本次只调用了只读的 `status`，没有调用任何 set/microphone 请求，也没有切换 listening**（避免触发语音动作和改变设备行为）。
- 启动日志（阶段 1）：
  ```
  microphone denoise level=high (webrtcdsp)
  waiting for a gamepad with R3; existing padd keeps control
  local Chinese speech recognition ready; mode=actions
  ```
  无报错；`NRestarts=0`。

**M0‑A 结论**：AIC3104 同时提供录音与播放 PCM；实际设备名 `CARD=aic3104`，当前编号 card 1，但驱动/服务均按名称寻址；参数与混音器状态完整；当前 duck-echo/mediad/robotd 均未占用设备，可直接用于测试。

---

## 3. 麦克风测试结果

### 3.1 测试方法

- 设备侧直接运行（duck-echo 保持 running、待机、未停止）：
  ```
  arecord -D plughw:CARD=aic3104,DEV=0 -f S16_LE -c 2 -r 48000 -d 12 /tmp/microduck-m0/mic_test_take3.wav
  ```
- 由于需要让用户明确“何时开始说”，前两次录音只用到开关/提示时机不同步，**没有采集到用户语音**（详见 §3.4，未作为证据）。第三次用笔记本播放中文语音提示（`cue.wav`：“录音开始，请说：Microduck audio test。”），随后用户靠近麦克风连续说了 4 遍 “Microduck audio test.”；12 秒原始文件中截取含 4 遍说话内容的 5.0 秒作为 `mic_test.wav`，同时保留 12 秒原始文件。
- 设备 `/tmp/microduck-m0/mic_test.wav` 已保存（再次上传）。本机证据 `M0验证/evidence/mic_test.wav`、`mic_test_take3.wav`。

### 3.2 最终文件参数（`mic_test.wav`）

| 参数 | 值 |
|---|---|
| 采样率 | 48000 Hz |
| 位深 / 编码 | 16-bit PCM（S16_LE），无压缩 |
| 声道数 | 2（立体声） |
| 帧数 / 时长 | 240,000 frames / 5.000 s |
| 文件大小 | 960,044 字节 |
| 左声道 (ch0) | 全部为 0（RMS -240 dBFS，峰值 0）；硬件未路由 |
| 右声道 (ch1) | RMS **-27.11 dBFS**；峰值 **-8.55 dBFS**（raw 峰值 12247）；削波采样 0；静音比例 0.0；DC 偏移 0.0115；有信号 |
| 右声道每秒 RMS | -27.2, -31.0, -30.5, -30.1, -35.6 dBFS |
| 用户确认 | 笔记本播放后：“听到了我的声音，清晰可辨” |
| 采集环境 | 用户靠近麦克风（约 10–30 cm），连续说 4 遍 |

### 3.3 12 秒原始文件 `mic_test_take3.wav`（含提示音与风扇底噪）

- 格式同上：48000 Hz / 16-bit / 2ch / 12.0 s。
- 右声道 RMS -23.44 dBFS，峰值 0 dBFS，削波 1026 个采样（约 0.18%），削波出现在录音开始的瞬态。
- 每秒 RMS：-17.2（0–1 s：开机爆音 + 笔记本提示音）、-28.1、-30.1、-37.0、-37.2、-27.1、-31.1、-30.4、-29.8、-37.0、-37.0、-37.2 dBFS。
- 100 ms 包络显示：0.0 s 处 -4.3 dBFS 的启动瞬态；约 5.1–8.7 s 为 4 段语音（-20 ~ -30 dBFS 平台）；其余为约 -34 ~ -37 dBFS 的稳定风扇底噪。
- 由此估计：靠近说话时语音RMS约 -27 dBFS，底噪约 -35 ~ -37 dBFS，语音在底噪之上约 8–15 dB；4 段语音可分辨。

### 3.4 失败/重试记录（重要，不能省略）

| 录音 | 大小/时长 | ch1 RMS | ch1 峰值 | 削波采样 | 结果 |
|---|---|---|---|---|---|
| `mic_test.wav`（第一次，11:14） | 960,044 B / 5 s | -18.73 dBFS | 0 dBFS | 2,296 | 用户回放确认“是风扇的声音”，未在窗口内说话；**不采用** |
| `mic_test_take2.wav`（11:40，重启后） | 1,536,044 B / 8 s | -14.49 dBFS | 0 dBFS | 12,474 | 前 0.3 s 全幅瞬态，之后 -36 ~ -38 dBFS 底噪，用户未出声；**不采用** |
| `mic_test_take3.wav`（11:46） | 2,304,044 B / 12 s | -23.44 dBFS | 0 dBFS | 1,026（仅启动瞬态） | **有效**，4 段语音可辨，用户确认 |
| `mic_test.wav`（最终，从 take3 截取 4.9–9.9 s） | 960,044 B / 5 s | -27.11 dBFS | -8.55 dBFS | 0 | **有效，最终交付** |

### 3.5 麦克风结论

- **采集成功：PASS**（最终有效录音有真实语音，且用户确认可辨）。
- **限制**：
  1. 只有右声道有效（ch0 恒为 0）；处理时必须取 channel 1，或把右声道复制为单声道。
  2. **每次打开采集都会出现 0.1–0.3 s 的启动瞬态**（可到 0 dBFS 并削波，之后按 -0→-15→-26→-34 dBFS 衰减）。在 take1、take2、take3 中都出现。Audio Bridge 必须丢弃每次录制开头的至少 250–300 ms，或在硬件/驱动层处理。
  3. 稳态底噪偏高：风扇噪声约 **-35 ~ -37 dBFS**（100 ms RMS），语音必须靠近（约 10–30 cm）且音量足够才有 8–15 dB 的信噪比。**没有验证**远场/正常距离识别效果。
  4. 没有做 AEC、没有验证与扬声器同时工作时的回采效果。
  5. 未修改 PGA 增益（当前 60/60 = 30 dB）或降噪配置；如果后续需要更高信噪比，应作为受控实验单独评估，不能在 M0 擅自调整。

---

## 4. 扬声器测试结果

### 4.1 测试文件（笔记本生成 → 传到 Microduck）

`/tmp/microduck-m0/speaker_test.wav`：

| 参数 | 值 |
|---|---|
| 内容 | 440 Hz 正弦，20 ms 淡入淡出，1.0 s |
| 采样率 | 24000 Hz |
| 位深 / 编码 | 16-bit PCM（S16_LE），单声道 |
| 文件大小 | 48,044 字节 |
| RMS / 峰值 | -19.61 dBFS / -16.48 dBFS（peak raw 4915） |
| 削波 / 静音 | 0 / 0 |

另生成 `speaker_test_2s.wav`（2 s、同频率、峰值 -16.48 dBFS）用于独占性和交替测试。

### 4.2 播放结果

- 命令：`aplay -D plughw:CARD=aic3104,DEV=0 /tmp/microduck-m0/speaker_test.wav`
- 返回 `rc=0`；开始 11:53:11.840，结束 11:53:12.918（约 1.08 s）。
- 播放前/后 duck-echo `listening=false`，不持有 `/dev/snd`；播放后 `duck-echo`、`mediad`、`padd`、`robotd` 均 `active`；journal 无新增条目。
- 用户确认：“**听到了，音量适中、清晰**”。没有报告破音、杂音、断裂或明显延迟（延迟问题用户“没注意”，未量化）。
- 阶段 2（15:43）再次播放 `speaker_test_2s.wav`，`aplay rc=0`；说明在最终网络/重启后播放链路仍正常（该次未要求用户主观确认）。
- 未把系统音量调高；文件本身为低幅度（约 -16.5 dBFS 峰值）；系统混音器未做任何修改。

### 4.3 限制

- 直接 `plughw` 播放为独占；如有其他客户端（duck-echo/robotd）占用，会返回 EBUSY。
- 本次只验证了 24 kHz 单声道 S16_LE 通过 `plughw` 的播放；未验证高音量/长时间播放的失真与温升。
- 未验证`dmix`共享播放；未验证 AEC。

---

## 5. 双向音频测试（D1 / D2）

### 5.1 D1：独立采集和播放

| 方向 | 结果 | 证据 |
|---|---|---|
| 麦克风 → WAV → 笔记本播放 | **PASS**。设备 `arecord` 5 s 抓取真实语音；SCP 回笔记本后用 Windows 播放器播放，用户确认清晰可辨 | `M0验证/evidence/mic_test.wav`；用户确认记录 |
| 笔记本生成 WAV → 传输到设备 → 设备扬声器播放 | **PASS**。Python 生成 24 kHz 单声道 1 s 音调 → SCP 到设备 → `aplay` 成功 → 用户确认从机器鸭听到、音量适中清晰 | `M0验证/evidence/speaker_test.wav`、`raw/M0C-speaker-play-1155.txt` |

### 5.2 D2：Push-to-Talk 模式可行性实测

设备侧执行（详见 `M0验证/raw/M0D-exclusive-alt-1200.txt`）：

| 测试 | 过程 | 结果 |
|---|---|---|
| 录音独占 | `arecord` 5 s 运行中（`pcm0c: state RUNNING`）再开第二个 `arecord` | 第二个返回 `audio open error: Device or resource busy`（rc=1）；第一个 `rc=0`；释放后 `pcm0c: closed`，再录 `rc=0` |
| 播放独占 | `aplay` 2 s 运行中（`pcm0p: state RUNNING`）再开第二个 `aplay` | 第二个 `Device or resource busy`（rc=1）；第一个 `rc=0`；释放后 `pcm0p: closed`，再播 `rc=0` |
| 录音/播放交替 | 录 2 s → 播 2 s → 录 2 s → 播 2 s | 4 次全部 `rc=0`；每次结束后 PCM 状态均 `closed` |
| 同时录放（附加） | 录 3 s 期间同时播 2 s | 两者均 `rc=0`；结束后均 `closed`（说明硬件/驱动可同时捕获与播放；**没有做 AEC，也没有评估回声/打断**） |
| 服务状态 | 上述过程中及结束后 | `duck-echo`、`mediad`、`padd`、`robotd` 全程 `active`，NRestarts=0；`duck-echo listening=false` |
| 控制接口（只读） | 查询 `/run/duck-echo/control.sock` 的 `status` | 正常返回待机状态；未执行 `set listening=true` 等状态切换 |

### 5.3 结论

1. **录音时能否独占麦克风**：能。`arecord` 打开后独占，其他客户端 EBUSY。
2. **录音结束后能否释放**：能，PCM 状态恢复 `closed`，再次打开成功。
3. **播放时能否独占扬声器**：能。
4. **播放结束后能否释放**：能。
5. **录音/播放交替切换**：正常，连续 2 个循环均成功。
6. **独立 Audio Bridge 管理设备**：**目前不存在**，需要开发；`arecord`/`aplay` 直接调用已验证可用。M0 未新增常驻服务。

**关于 duck-echo**：

- 当前 duck-echo 默认 `listening=false`，**不持有设备**。在此状态下，直接使用 `plughw:CARD=aic3104,DEV=0` 做 PTT 录音/播放**不需要停止或暂停 duck-echo**；本次音频测试全程未停 duck-echo。
- 一旦用户按 R3 使 duck-echo 进入 `listening=true`，它会打开麦克风；若此时 Audio Bridge 正在采集，duck-echo 会失败（EBUSY）；反之亦然。需要由上层协调：启动 PTT 前查询 `status`，保证 `listening=false` 且 `music=false`，并与用户约定 AI 会话期间不按 R3；或者未来在获得明确批准后实现 duck-echo 与 Bridge 的 handoff。
- duck-echo 有可控的运行时接口（control.sock，`set listening=false/true`），可在不重启服务的情况下停止/恢复它的采集。**本次未实际切换**：因为切换到 `listening=true` 会启动本地中文命令识别，存在误触机器人动作的风险。该接口“存在性”由源码+只读 status 确认，状态切换本身 **NOT TESTED**。
- **是否需要 Audio Bridge**：需要。建议在设备上增加一个轻量 Audio Bridge，作为唯一设备持有者，按 PTT 顺序申请→采集→释放/播放；与 duck-echo 通过 `status` 做冲突检查与退避，处理 EBUSY。**不能**在 M1 中假定任意两个进程可同时使用 `plughw`。

---

## 6. 网络测试（最终阶段 2，学校路由器）

### 6.1 网络环境

| 项目 | 笔记本 | Microduck |
|---|---|---|
| 接口 | 以太网 2（有线） | `wlan0`（Wi‑Fi） |
| IPv4 | `192.168.1.110/24` | `192.168.1.111/24` |
| 默认网关 | `192.168.1.1` | `192.168.1.1` |
| 说明 | Windows 将 `MERCURY_98CE` 识别为 **Private** 网络 | 设备经 Wi‑Fi 获取 DHCP 地址 |

- 同属 `192.168.1.0/24`，能否互访：**能**（见下）。
- 没有在路由器上检查 AP 隔离配置；以实际 ping/TCP/WS 结果判断**无客户端隔离影响**。
- 设备 mDNS 名 `duck-0fb4.local` 可解析到 `192.168.1.111`。

### 6.2 基础连通性

| 方向 | 方法 | 结果 |
|---|---|---|
| 笔记本 → Microduck | `ping -n 100 -w 2000 192.168.1.111`（保存于 `raw/M0E-ping-laptop-to-device-1552.txt`） | **100/100，0% 丢包**；RTT min 1 ms / max 14 ms / avg 2 ms |
| Microduck → 笔记本 | `ping -c 100 -W 2 192.168.1.110` | **BLOCKED（权限原因，不是网络不可达）**：`ping: socktype: SOCK_RAW ... Operation not permitted`；设备 `ping_group_range=1 0`，SOCK_DGRAM ICMP 报 `PermissionError`；`fping` 同样需要 raw 权限。未使用 sudo/未修改内核参数。用 TCP/WS（均由设备主动发起）验证设备→笔记本方向 |
| 双向 | TCP/WebSocket（下节） | **PASS** |

> 补充说明：阶段 1 在手机热点上做过一次 ping（`10.89.136.207 -> 10.89.136.4`），显示 100 包丢 36 包（36%）；该次测试与用户手柄接管、设备失联/重启/搬动同时发生，不能归因于 Wi‑Fi 质量，已作废，不纳入结论。

### 6.3 TCP Echo 测试（笔记本服务端，Microduck 主动连接）

- 笔记本运行临时 `tcp_echo_server.py` 监听 `0.0.0.0:18080`（服务端日志：ACCEPT from 192.168.1.111）。
- 设备运行 `tcp_echo_client.py 192.168.1.110 18080 1000 64`，结果见 `raw/M0E-tcp-client.json`：

| 指标 | 结果 |
|---|---|
| 连接方式 | 设备 `192.168.1.111:40004` → 笔记本 `192.168.1.110:18080` |
| 连接建立 | 12.217 ms |
| 发送/成功回显 | 1000 / 1000 |
| 丢包 / 内容不匹配 / 错误 | 0 / 0 / 0 |
| RTT 平均 / 最小 / 最大 | 2.381 / 1.512 / 18.944 ms |
| P50 / P95 / P99 | 2.055 / 3.810 / 7.383 ms |
| RTT 标准差 | 1.333 ms |
| 4 KiB 批量回显（附加） | 200/200 成功；0.938 s；约 0.437 MiB/s（单程估算，Python 串行收发） |
| 断连 | 无 |

### 6.4 WebSocket Echo 测试（JSON 文本 + Binary 二进制）

- 笔记本运行 `ws_echo_server.py`（`websockets 17.4`）监听 `0.0.0.0:18081`。
- 设备用纯标准库实现的 RFC6455 客户端（设备上无 websockets 库），结果见 `raw/M0E-ws-client.json`：

| 指标 | 结果 |
|---|---|
| WS 握手 | 成功（HTTP 101）；`handshake_ms`=20.342；Server: `Python/3.12 websockets/17.4` |
| JSON 文本帧 | 发送 300，成功 300，丢 0；RTT 平均 3.026 ms；P50 2.671；P95 4.648；P99 10.902；max 15.113 ms |
| Binary 二进制帧（4096 B，带 4 字节序号） | 发送 300，成功 300，丢 0；序号/内容完整性 100%；RTT 平均 7.350 ms；P50 6.721；P95 10.378；P99 17.929；max 19.881 ms |
| 错误 | `first_error: null` |
| 服务端观察 | 来自 `192.168.1.111:32874`，text 300、binary 300、bytes 1,260,190，无异常 |

### 6.5 网络结论

- **Microduck 与笔记本在同一局域网、可双向稳定通信**：设备主动发起的 TCP 与 WebSocket 全部成功，1000 条 64 B 消息与 300 条 JSON + 300 条 4 KiB Binary 帧 0 丢失、0 错包，文本 RTT P95 约 4.6 ms，Binary 4 KiB RTT P95 约 10.4 ms。
- 为让设备主动连入笔记本，Windows 防火墙必须允许对应入站端口。本次经用户批准临时放行 **TCP 18080–18081，仅来源 192.168.1.111、Private 配置**；**规则尚未删除**（见 §1.4）。
- 局限与注意：
  - 本测试在**中国学校路由器**完成，只代表该局域网环境；不代表 CES 现场网络或公网。
  - 设备→笔记本的 ICMP ping 因缺少 raw 权限无法测，不构成通信障碍（TCP/WS 已证明该方向可达）。
  - 测试时长为秒级到百秒级，未做长时间（小时级）稳定性拷机。

---

## 7. Qwen Realtime 接入可行性（M0‑F）

### 7.1 出口区域与网络路径

**实测（ipinfo.io/json，仅取地区字段）**：

| 路径 | 出口 IP | 位置 | 运营商/组织 |
|---|---|---|---|
| 笔记本直连（不经过本机系统代理） | `58.60.1.15` | 中国 广东 深圳 南山（CN） | AS4134 CHINANET BACKBONE |
| 笔记本 Windows 系统代理 `127.0.0.1:15556` | `38.77.133.210`（另一路 `38.77.133.169`） | **美国 纽约（US, NY）** | AS174 Cogent Communications |

- 笔记本 WinINET 设置：`ProxyEnable=1`，`ProxyServer=127.0.0.1:15556`。因此浏览器/Python urllib 等走系统代理时表现为美国纽约出口；`curl` 直连不走代理时表现为中国广东出口。**物理位置仍是中国校园网**，本次“美国网络”验证是**经由本机代理的美国出口模拟**，不是 CES 场馆网络。
- 未修改代理/网络配置。
- 相关探测 `curl` 在 Windows Schannel 下首次因 CRL 检查离线报 `CRYPT_E_REVOCATION_OFFLINE`（本地代理环境），用 `--ssl-no-revoke` 后可完成；Python 的 TLS 校验正常。已在报告中注明，不作为服务端问题。

### 7.2 当前 SDK / 依赖

| 项目 | 实测 |
|---|---|
| 笔记本 Python | 3.12.10 |
| `dashscope`（官方 Python SDK） | **未安装** |
| `websockets` | 17.4（已安装，本次用于原始 WebSocket 探测） |
| `websocket-client` | 1.9.2（已安装） |
| 官方 SDK 要求（官方文档，2026‑12‑11 更新） | **≥ 2.0.1** |
| API Key 环境变量 | `DASHSCOPE_API_KEY`、`QWEN_API_KEY`、`ALIBABA_CLOUD_ACCESS_KEY_ID`、`OPENAI_API_KEY`、`DASHSCOPE_BASE_URL` 在 Process/User/Machine 均为 **未设置** |
| Workspace ID / Region | 未提供；无可用 API Key |

### 7.3 官方文档要点（以当前官方文档为准）

来源（均为 2026‑12 官方文档）：

1. [Region and service deployment scope — Model Studio](https://www.alibabacloud.com/help/en/model-studio/regions)（更新 2026‑12‑10）
   - 地域：中国（北京）、新加坡、美国（弗吉尼亚）、德国（法兰克福）、日本（东京）、中国（香港）；均支持 **Real-time** 功能（特性表）。
   - 每个地域有独立接入域名、API Key、模型列表，**不能跨地域混用**。
   - 美国（弗吉尼亚）：推荐专属业务空间域名 `{WorkspaceId}.us-east-1.maas.aliyuncs.com`；该页表格把 DashScope 域名标为 Not supported；**但**官方美国（弗吉尼亚）地域页（更新 2026‑11‑30）说明支持 `dashscope-us.aliyuncs.com`（HTTP、SSE、WebSocket，存量兼容），并提供 `{WorkspaceId}.us-east-1.maas.aliyuncs.com`。两页存在口径差异，接入前以控制台为准。
2. [Qwen-Omni-Realtime WebSocket access](https://help.aliyun.com/en/model-studio/omni-realtime-websocket-access)（更新 2026‑12‑02）
   - WebSocket 地址格式：
     - 中国（北京）：`wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model=<model>`
     - 新加坡：`wss://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/realtime?model=<model>`
   - 新模型 `qwen3.8-omni-flash-realtime` **必须**使用业务空间专属域名；旧型号可继续使用原域名：北京 `wss://dashscope.aliyuncs.com`、新加坡 `wss://dashscope-intl.aliyuncs.com`。
   - 鉴权：握手请求头 `Authorization: Bearer <API_KEY>`。
   - 示例模型 `qwen3.8-omni-flash-realtime`；旧型号 `qwen3-omni-flash-realtime-2025-09-15`。
   - 该页未给出面向 Qwen‑Omni‑Realtime 的美国专属实时地址；美国地域实时模型需在控制台“可用模型”确认。
3. [Qwen-Omni-Realtime Python SDK](https://www.alibabacloud.com/help/en/model-studio/realtime-websocket-python-sdk-qwen-omni-realtime)（更新 2026‑12‑11）
   - **SDK 版本 ≥ 2.0.1**；通过 `client.audio.realtime.connect(model=...)` 建立会话；`ws_url` 默认按 Client 的 workspace/region 选择新加坡/北京业务空间域名。
   - 订阅事件：`session.created`、`session.updated`、`response.audio.delta`、`response.audio_transcript.done` 等。
4. [地域及接入域名（美国弗吉尼亚）](https://help.aliyun.cn/zh/model-studio/usa-virginia-global)（更新 2026‑11‑30）
   - US(Virginia) 支持 `dashscope-us.aliyuncs.com` 与业务空间专属域名，协议支持 WebSocket；模型列表独立。
   - 具体 `qwen3.8-omni-flash-realtime` 是否在 US 地域上架，文档未在本页逐项列出，需登录控制台确认。

### 7.4 实际网络/握手探测结果（不携带任何 API Key）

测试脚本：`M0验证/scripts/qwen_connectivity_probe.py`，分别用 direct（中国直连）与 proxy（经本机代理 → 美国纽约出口）执行；仅做 DNS→TCP→TLS→无认证 WebSocket Upgrade，并记录响应。原始结果：`raw/M0F-qwen-probe-direct-1541.jsonl`、`raw/M0F-qwen-probe-usproxy-1541.jsonl`。

| 探测目标（文档依据） | 经美国代理出口结果 | 中国直连结果 |
|---|---|---|
| 新加坡旧域名 `/api-ws/v1/realtime?model=qwen3-omni-flash-realtime-2025-09-15`（官方旧端点/旧模型） | CONNECT 0.69 ms；TLS 2050 ms；升级响应 **HTTP/1.1 401 Unauthorized**；500 ms；body `{"code":"InvalidApiKey","message":"No API-key provided."}`；`server: istio-envoy` | 第一个 IP TCP 连接 10 s 超时；换 IP 后连上（TCP 21.2 s 的慢重试）；升级响应同样 401 |
| 北京旧域名 `/api-ws/v1/realtime?model=qwen3-omni-flash-realtime-2025-09-15`（官方旧端点/旧模型） | CONNECT 12.11 ms；TLS 2027 ms；**401 Unauthorized**；490 ms；body 同上 `InvalidApiKey` | TCP 45 ms；TLS 49 ms；**401 Unauthorized**；85 ms；body 同上 |
| 美国 `dashscope-us.aliyuncs.com/api-ws/v1/realtime?model=qwen3-omni-flash-realtime-2025-09-15`（**探索性**：官方美国地域页列出该域名，但未文档化这条实时路径+旧模型组合） | CONNECT 0.59 ms；TLS 2305 ms；**HTTP/1.1 404 Not Found**（空 body） | TCP 260 ms；TLS 533 ms；**404 Not Found** |
| 新加坡旧域名 + 最新模型 `qwen3.8-omni-flash-realtime`（**探索性**：官方要求新模型使用业务空间域名） | CONNECT 13.9 ms；TLS 2542 ms；**401 Unauthorized**（`InvalidApiKey`） | 401（连接很慢，约 21 s 建连） |

**如何解读**：

- 经美国代理出口，TLS 与 HTTP 层能够到达新加坡/北京官方旧端点，服务端返回的是**鉴权失败 401**（不是网络不可达）。TLS 证书验证通过（CN `*.aliyuncs.com`，有效期至 2027‑04‑30，TLSv1.3）。
- 美国 `dashscope-us.aliyuncs.com` 结合旧实时模型/路径返回 404，说明该组合不被服务；**不能**据此认为 US 地域不支持实时；官方推荐的 US 业务空间专属地址 **必须带 `{WorkspaceId}`**，本次没有 Workspace ID，无法构造真实地址。
- 由于没有 API Key，**没有发生 101 Switching Protocols，没有创建会话，没有收到任何文本或音频事件**。401 只证明“网络可达 + 需要鉴权”，**不构成接入成功**。

### 7.5 结论与用户需要完成的操作

**M0‑F 结论：BLOCKED（网络可达性部分 PASS，认证握手/会话/响应 BLOCKED；真实美国现场网络 NOT TESTED）**

需要用户提供/执行：

1. 在阿里云百炼（Model Studio）控制台开通目标地域（建议 CES 用 **美国（弗吉尼亚）us-east-1**；如该地域未上架 `qwen3.8-omni-flash-realtime`，则选新加坡 `ap-southeast-1` 或北京 `cn-beijing`）并**确认实时模型已在对应地域上架**。
2. 创建对应地域的 API Key 和 **Workspace ID**；在笔记本环境中以环境变量（如 `DASHSCOPE_API_KEY`）注入，**不要写入日志/仓库**。
3. 安装官方 Python SDK：`pip install "dashscope>=2.0.1"`（建议独立 venv，按需一并安装音频依赖）。
4. 使用官方 SDK 建立 Realtime 会话：`model=qwen3.8-omni-flash-realtime`（或控制台确认的可用模型），地址使用对应地域的业务空间专属域名：
   - US：`wss://{WorkspaceId}.us-east-1.maas.aliyuncs.com/api-ws/v1/realtime`
   - 新加坡：`wss://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/realtime`
   - 北京：`wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime`
5. 在**真实美国现场网络**（CES 场馆 Wi‑Fi / 美国线路，而不是本机中国网络+代理）复测：握手、`session.update`、`session.created`/`session.updated`、发送 PCM、收到文本和音频事件，并记录首包/首字延迟。
6. 以上未完成前，**不得把 Qwen Realtime 记为已验证**；本报告没有编造任何 Key、Workspace、Endpoint 或响应。

---

## 8. 资源情况

### 8.1 空闲基线

| 时间 | load average | 内存 used / available | 温度 soc / gpu | 说明 |
|---|---|---|---|---|
| 11:06（阶段 1 初始） | 1.20 / 1.14 / 1.10 | 589 MiB used | 71.7 °C / 67.5 °C | Studio 页面/robotd-update 轮询期间 |
| 11:31（重启后） | 1.57 / 0.63 / 0.23 | — | 61.1 °C / 58.3 °C | 刚启动 |
| 14:49（搬动后、空闲） | — | — | 61.1 °C / 57.8 °C | 重启后约 15 min |
| 15:42:46（阶段 2 测试前） | 0.58 / 0.47 / 0.46 | 554 MiB used / 1413 available | 62.8 °C / 58.9 °C | 服务全部 active，NRestarts=0 |
| 15:50:07（最终） | 0.84 / 0.60 / 0.51 | 558 MiB used / 1409 available | 62.8 °C / 59.4 °C | 服务全部 active，NRestarts=0 |

主要进程（15:42 空闲采样）：Studio `python3` PID 1093 RSS 204 MB（9.7% CPU）；duck-echo `python3` PID 1156 RSS 148 MB（0.3%）；`mediad` 63.7 MB；`robotd` 47 MB（9.0%）；其余较小。系统内存 1967 MiB，Swap 983 MiB 未使用（0）。

### 8.2 音频操作期间的采样（M0‑G，15:43:17–15:43:36）

脚本 `M0验证/scripts/resource_observe.sh` 每 0.5 s 采样 `/proc/stat`、`/proc/meminfo`、thermal、`loadavg`；期间执行一次 `arecord` 4 s 和一次 `aplay` 2 s。原始数据 `raw/M0G-resource-observe-1545.txt`。

| 指标 | 采样结果（14 s，28 个点） |
|---|---|
| CPU 总利用率 | 平均 **8.2%**；中位数 7.8%；P95 12.8%；最高 24.2%；最低 2.5% |
| 内存可用 | 1409–1413 MiB（进程 used 约 554–558 MiB） |
| 温度 | soc 59–61 °C；gpu 58–59 °C（无上升趋势） |
| load1 | 0.43–0.50 |
| 音频操作 | `arecord` 4 s：`rc=0`；`aplay` 2 s：`rc=0` |
| 服务状态 | `duck-echo`、`mediad`、`padd`、`robotd`、`microduck-studio`、`tofd`、`configd` 全部 `active`，`NRestarts=0` |
| 音频设备 | 前后均无 `/dev/snd` fd；duck-echo 仍 `listening=false` |
| 日志 | `journalctl -u duck-echo -u mediad -u robotd -u padd` 在测试窗口内无 error/warn/underrun/overrun 条目 |
| 网络 | `wlan0` RX/TX errors/dropped 均为 0 |

### 8.3 对现有服务的影响

- 测试期间**未启动任何机器人运动任务**；未调用 robotd/padd 的动作接口；未停止/重启任何服务。
- 观察窗口内 `robotd`、`mediad`、`duck-echo`、`microduck-studio`、`padd` 均保持 active 且无重启，未观察到异常日志。
- 局限：只做了 14 s 的高频采样与约 1 小时的总体状态观察（中间经过用户两次重启）；未做持续 30 分钟以上的浸泡测试，也未在 WebRTC 视频/音频会话或机器人运动负载并存时测试。

---

## 9. 风险清单

| # | 风险 | 证据 | 影响 | 建议缓解 |
|---|---|---|---|---|
| 1 | 每次采集开头有 0.1–0.3 s 启动爆音/削波 | 3 次 take 均出现（take3 起始 100 ms 为 -4.3 dBFS，原始峰值 0 dBFS，削波 1026 采样） | 云端 ASR/VAD 误触发、首帧噪声、用户听到爆音 | Bridge 每次 fetch 丢弃前 250–300 ms；必要时从硬件/驱动层排查 pop |
| 2 | 板载麦克风只有右声道，且底噪高（约 -35~-37 dBFS 风扇声） | 左声道全 0；最终 5 s 语音 RMS -27.11 dBFS | 必须靠近说话（本次 10–30 cm）；远场识别差；云端语音识别可能受风扇影响 | 取 channel 1；开启/评估 WebRTC 降噪（duck-echo 现为 high）；后续可评估增益/加装外接麦；M1 做距离/噪声矩阵 |
| 3 | `plughw` 设备独占，第二个进程 EBUSY | D2 实测 | duck-echo（R3 聆听）、robotd 提示音、mediad WebRTC 音频与 Audio Bridge 可能互相抢占 | Bridge 作为唯一持有者；先查 duck-echo status；遇 EBUSY 重试/让路；不要同时启用 duck-echo 语音和 AI 会话；对 robotd 音效做互斥或延后 |
| 4 | duck-echo 状态切换可能触发语音命令/动作 | 源码 `listening=true` 启动 Vosk 识别；本次未切换 | 安全风险（误识别可能触发动嘴/坐站等，虽然 `walk` 被拒） | M1 期间保持 duck-echo 待机；禁用/不触发 R3；如需交接，需经过单独评审并准备急停 |
| 5 | robotd 使用 `aplay` 播放声音 | 存在 `[aplay] <defunct>` 子进程；robotd 由 root 运行 | 与 Bridge 播放冲突（EBUSY）；突然提示音插入对话 | Bridge 捕获 EBUSY 并重试；M1 评估将 robotd 声音与 AI 播放串行化 |
| 6 | mediad WebRTC 可能占用麦克风/音频 | 当前无音频 fd，但未做活动 WebRTC 会话测试 | 打开音频桥时冲突或隐私风险 | M1 测试连接 WebRTC 时的音频占用；AI 会话期间不启用远程音频 |
| 7 | Windows 防火墙默认拦截入站 | 本次必须临时添加 TCP 18080–18081 规则才能测试 | 生产笔记本服务若未放行，设备连不上 | 给 Bridge 服务设置固定端口，并添加**仅来源设备 IP 的私有配置规则**；不要关闭防火墙；本次临时规则待用户删除 |
| 8 | 临时防火墙规则仍存在 | §1.4 | 安全面暴露 2 个端口给设备 IP | 用户运行 `fw_remove_temp.ps1` 或按命令删除 |
| 9 | 设备→笔记本 ICMP 不可用（权限） | `SOCK_RAW Operation not permitted`, `ping_group_range=1 0` | 影响运维诊断方式，不影响 TCP/WS | 用 TCP/WS 健康检查；如需要 ICMP 给 `ping` 赋 capability（需管理员，M0 未做） |
| 10 | 网络结论来自学校路由器，非 CES 现场 | §1.2/§6 | 现场可能存在隔离/高负载/丢包 | CES 现场复测同 LAN 内 RTT/丢包/TCP/WS |
| 11 | 早期手机热点下 SSH 超时/带宽不稳定 | 阶段 1 中断，受重启/搬动干扰 | 热点场景可能不适合实时语音 | 使用稳定路由器；对热点场景另行测试 |
| 12 | Qwen API Key/Workspace 缺失 | 环境变量全部未设置 | 无法验证云端握手、会话、音频事件 | 按 §7.5 申请 Key/Workspace/SDK 后复测 |
| 13 | Qwen 物理美国网络未测，仅本机代理出口 | ipinfo：直连 CN，代理 US NY | CES 现场网络延迟/可达性未知 | CES 现场或真实美国线路按 §7.5 复测 |
| 14 | Qwen US 地域模型是否上架未确认 | 官方 regions/US 页面口径不一，实时接入文档只列北京/新加坡业务空间域名 | 可能选错地域/端点 | 登录控制台确认 us-east-1 的模型列表并创建 Workspace |
| 15 | 官方 Python SDK 版本要求 ≥2.0.1，当前未安装 | 官方文档 + `dashscope` false | 直接按旧 SDK 示例可能失败 | 建独立 venv 安装 dashscope ≥2.0.1 并锁定版本 |
| 16 | 缺少 AEC，全双工未验证 | 未测回声；仅验证可同时录放 | 若未来做连续对话，扬声器回灌可能触发 VAD/打断 | M1 保持 PTT；M2 再评估 WebRTC AEC/半双工 |
| 17 | `/tmp` 为 tmpfs，重启会丢证据/临时文件 | 实测重启后 `/tmp/microduck-m0` 消失 | 证据/日志只在内存 | 正式交付把日志/配置固化到持久目录（需评审） |
| 18 | 设备录音/播放测试窗口短，未做长期稳定性 | 14 s 采样 + 约 1 h 状态 | 长时间运行可能出现漂移/过热/内存泄漏 | M1 做 30–60 min 浸泡与内存/温度监控 |
| 19 | Studio/robotd-update 轮询占 CPU | 阶段 1 基线 load 1.2，Studio 9.7% CPU | CPU 争用可能影响实时音频 | 采样 8.2% 均值、24% 峰值，暂时够用；如紧张可降低轮询 |

---

## 10. M0 验收结论

标记说明：PASS = 已实际测试通过；FAIL = 实测失败；BLOCKED = 因权限/占用/缺必要条件无法测试；NOT TESTED = 未执行。

| # | 验收项 | 结论 | 依据/备注 |
|---|---|---|---|
| 1 | 系统信息只读检查（OS/CPU/内存/磁盘/IP/音频卡） | **PASS** | §1、§2；`M0A-device-probe-1110.txt` |
| 2 | ALSA 设备/参数/混音器检查（AIC3104 采集+播放） | **PASS** | §2；`M0A-hwparams-1120.txt`、`M0A-mixer-status-1115.txt` |
| 3 | 音频占用分析（是否被 duck-echo/mediad 独占） | **PASS** | 无 `/dev/snd` fd；`listening=false`；duck-echo 待机不占用 |
| 4 | Microduck 自身麦克风真实采集（5 s WAV，含真实语音） | **PASS** | §3；`mic_test.wav`，用户确认“听到了我的声音，清晰可辨” |
| 5 | 麦克风音质/底噪/削波/启动瞬态记录 | **PASS**（记录） | §3.2–3.5；发现启动瞬态与风扇底噪 |
| 6 | Microduck 自身扬声器播放外部生成音频 | **PASS** | §4；`aplay rc=0`，用户确认“音量适中、清晰” |
| 7 | 笔记本播放 Mic WAV；设备播放笔记本生成的 WAV（D1） | **PASS** | §5.1 |
| 8 | 录音独占 + 结束后释放 | **PASS** | 第二路 EBUSY；释放后 `closed`、二次打开 rc=0 |
| 9 | 播放独占 + 结束后释放 | **PASS** | 同上 |
| 10 | 录音/播放交替（PTT 顺序） | **PASS** | 2 个完整循环均 rc=0 |
| 11 | 同时录放（附加硬件探测） | **PASS**（无 AEC） | 3 s 采集与 2 s 播放重叠均 rc=0 |
| 12 | duck-echo 暂停/恢复接口（control.sock）可用性 | **NOT TESTED**（源码+只读 status 确认存在） | 未实际切换 listening，避免触发本地语音/动作 |
| 13 | duck-echo 处于聆听/音乐状态时与桥共存 | **NOT TESTED** | 会冲突；未在激活状态测试 |
| 14 | 独立 Audio Bridge 管理设备 | **NOT TESTED**（尚未开发；可行性已验证） | 建议 M1 实现 |
| 15 | 笔记本↔Microduck 同 LAN 连通 | **PASS** | 192.168.1.110 ↔ 192.168.1.111 |
| 16 | 笔记本 → Microduck ping（丢包/RTT） | **PASS** | 100/100，0% 丢包，avg 2 ms |
| 17 | Microduck → 笔记本 ping | **BLOCKED**（缺 CAP_NET_RAW/权限；非网络故障） | §6.2；由 TCP/WS 反向验证 |
| 18 | TCP Echo（设备主动连笔记本，≥1000 条） | **PASS** | 1000/1000，0 丢包，0 错包；avg 2.381 ms，P95 3.810 ms |
| 19 | WebSocket（JSON 文本 + Binary 帧，序号/完整性） | **PASS** | 300/300 + 300/300；P95 4.648 / 10.378 ms |
| 20 | 局域网双向稳定性/断连 | **PASS**（短时） | 0 断连；未做小时级浸泡 → 长稳 **NOT TESTED** |
| 21 | 笔记本当前出口区域确认 | **PASS** | 直连 CN；系统代理出口 US NY |
| 22 | Python SDK/依赖版本确认 | **PASS**（现状确认） | dashscope 未安装；官方要求 ≥2.0.1 |
| 23 | Qwen Realtime 端点 TCP/TLS/HTTP 可达性（美国代理出口） | **PASS**（仅网络可达） | 新加坡/北京旧端点返回 401 `InvalidApiKey` |
| 24 | Qwen Realtime 认证握手、会话创建、文本/音频事件 | **BLOCKED** | 无 API Key / Workspace；未发送认证 |
| 25 | Qwen Realtime 在真实美国网络下验证 | **NOT TESTED** | 仅本机代理模拟美国出口；物理位置中国校园网 |
| 26 | Qwen Realtime 美国（Virginia）业务空间域名实测 | **BLOCKED** | 需要 `{WorkspaceId}` + US API Key |
| 27 | 资源占用观察（CPU/内存/温度） | **PASS** | §8；CPU 平均 8.2%，峰值 24.2%，温度稳定 |
| 28 | 对现有服务无异常影响 | **PASS**（观察窗口内） | 全部 active，NRestarts=0，无 error/warn 日志 |
| 29 | 未启动运动、未改系统配置、未停 duck-echo | **PASS** | §1.3（除经授权仍未删的本机防火墙规则） |

**未通过/未验证项汇总**：duck-echo 激活态共存（NOT TESTED）、duck-echo 切换接口实际调用（NOT TESTED）、设备→笔记本 ICMP（BLOCKED）、Qwen 认证会话（BLOCKED）、真实美国网络（NOT TESTED）、长时稳定性（NOT TESTED）。

---

## 11. M1/M2 开发建议

1. **是否可以直接开发 Audio Bridge**：**可以直接开始 M1 的 Audio Bridge 设计与实现**，但必须在以下前提下：① `duck-echo` 保持默认 `listening=false`（AI 会话期间用户不再按 R3 触发本地语音）；② Bridge 是设备音频的唯一持有者，按 PTT 顺序串行采集/播放并处理 EBUSY；③ 丢弃每次采集开头 250–300 ms 的启动瞬态；④ 只取右声道并处理风扇噪声。云端接入的最终联调仍需先完成 §7.5 的密钥/区域/真实美国网络验证。
2. **是否需要修改音频设备管理方式**：建议**新增**独立 Audio Bridge 服务（设备侧或由 M1 定义的受控进程）来统一管理 `/dev/snd` 打开/关闭、重试和状态；**不建议在 M1 修改 duck-echo/mediad 的现有配置**。不要依赖 `dmix/dsnoop`（未验证，且 duck-echo 使用 `plughw` 直开）；如后续需要共享，再单独评审 ALSA 插件方案。
3. **是否复用 duck-echo 音频采集能力**：**不复用其采集实现/PCM API**（duck-echo 没有 PCM 流接口，控制 socket 只能切换开关/麦克风源/降噪档位，且 `listening=true` 会启动 Vosk 并可能执行机器人命令）。可复用的只有：设备名 `plughw:CARD=aic3104,DEV=0`、通道 1、48 kHz/S16_LE 参数经验和混音器默认路由。若要从 duck-echo 拿音频，需要改 duck-echo 代码（超出 M0 范围且需额外安全评审）。
4. **推荐的音频传输方式**：
   - 设备**主动连接**笔记本，WebSocket over TCP（`ws://` 或内网 `wss://`）；应用层协议：JSON 文本帧做控制/会话事件，Binary 帧传 PCM；或等价的长连接 TCP 长度前缀帧。实测设备→笔记本 WebSocket 握手 20 ms、文本 P95 4.6 ms、4 KiB Binary P95 10.4 ms。
   - 设备上目前没有 `websockets` 库，可：① 打包/安装依赖（需确认，属于设备环境变更）；② 复用本次的纯标准库 RFC6455 客户端实现（可移植，无第三方依赖）。建议先采用纯标准库实现，避免 M1 改动系统包。
   - 不要依赖设备→笔记本 ICMP 作为存活检测；使用 WebSocket ping/pong 或应用层心跳。
5. **推荐的 PCM 格式**：传输统一用 **24 kHz、单声道、S16_LE（16-bit PCM）**；这与本次播放实测格式一致，也是 Qwen Realtime 可配置的输出采样率之一（`output_audio_config` 可设 24 kHz；旧模型/当前默认输入需按所选模型的 `input_audio_config` 确认 16k/24k）。设备采集时取右声道，设备播放时接受 24 kHz 单声道 WAV/PCM（`aplay` 通过 `plughw` 可直接播；实测通过）。
6. **是否需要重采样**：需要。设备原生/duck-echo 路径为 48 kHz；若采集按 48 kHz 立体声抓取，再在 Bridge 里取右声道并重采样到 24 kHz（或 16 kHz，视所选 Qwen 模型要求）；若直接用 `arecord -r 24000` 让 `plughw` 做转换，可省去显式重采样，但应在 M1 验证转换质量与时延。播放侧 Qwen 返回 24 kHz PCM 时无需重采样，直接 `aplay`。
7. **是否存在硬件瓶颈**：
   - 音频输入：**风扇底噪高、只有单麦克风/右声道、启动爆音**是主要限制；需要近场说话和降噪，M1 应做距离/噪声测试和降噪评估（duck-echo 已有 `webrtcdsp` high 档配置可参考，但 Bridge 是否复刻需实测）。
   - 计算/内存：CPU 平均 8.2%（测试期间），内存可用约 1.4 GiB，能承载 PCM 采集/重采样/WebSocket；不是瓶颈。
   - 网络：学校路由器下 RTT 2–10 ms、0 丢包，足以支撑 24 kHz PCM（约 48 kB/s）；但这是 LAN，公网到 Qwen 的延迟和丢包尚未知。Wi‑Fi 功耗管理/热点环境稳定性需要 M1 长测。
   - 没有 AEC/双工验证；如果 M1 保持 PTT（录完再播），硬件能力足够；若 M2 要连续对话/打断，需单独评估 AEC（WebRTC/webrtcdsp）和扬声器回采。
8. **是否需要调整整体架构**：
   - 总体架构（Microduck 设备侧只负责采集/播放/运动，笔记本负责会话与大模型，云端负责推理）**保持不变**。
   - 设备侧增加：一个 Audio Bridge 进程/代理（独占 ALSA、丢弃起始瞬态、取右声道、按 PTT 控制、24 kHz PCM 与 WS 传输），以及可选的本地降噪。它不应持有摄像头/WebRTC 相关权限，不应暴露新的公网或 LAN 端口（**设备作为客户端主动外连**）。
   - 笔记本侧：新增 Audio Bridge 服务端/会话编排（FastAPI + WebSocket），临时/长期入站防火墙规则只针对设备 IP；保存音频到临时目录以便调试；Qwen 作为云端 Provider，使用 `dashscope>=2.0.1` 和对应地域的 Workspace 域名。
   - 运动/robotd/padd/mediad/Studio：M1 不改；但要在 Bridge 中处理 robotd 提示音与 duck-echo 的音频冲突（EBUSY 重试/状态检查）。如产品需要“随时按 R3 本地语音”与 AI 对话并存，则必须另行设计互斥/交接协议（M2 议题）。

---

## 12. 最终决策

**Microduck 是否已经具备接入云端实时语音大模型的硬件和网络基础？**

**结论：需要解决少量问题后开发。**

分项回答：

- **硬件基础（已实测具备）**：机器鸭的 AIC3104 采集与播放、真实语音采集、真实扬声器播放、PTT 顺序切换、局域网双向通信均通过；4 秒采集 + 2 秒播放期间 CPU 平均 8.2%、内存充足，服务不受影响。核心硬件/驱动链路工作正常。
- **本地网络基础（已实测具备，限该路由器）**：笔记本与 Microduck 同网段；100/100 ping（0% 丢包，avg 2 ms）；TCP 1000 条 0 丢包（P95 RTT 3.81 ms）；WebSocket JSON/Binary 各 300 条 0 丢包。作为实时语音的局域网传输已足够。
- **为开发需要先解决的小问题**：
  1. **音频接入与 duck-echo/robotd 的互斥**：设备独占，必须开发统一 Audio Bridge 并在 PTT 时保证 duck-echo 处于待机（或实现经审批的交接）；处理 robotd 提示音、mediad WebRTC 的潜在冲突。
  2. **采集质量**：每次采集丢弃 0.25–0.3 s 起始爆音；只使用右声道；针对风扇底噪（-35~-37 dBFS）做近场/降噪验证。
  3. **云端 Qwen Realtime 验证**：目前无 API Key/Workspace，未创建会话、未收到文本/音频事件（BLOCKED）；且只能在代理出口模拟美国，不是真实美国网络（NOT TESTED）。需按 §7.5 提供密钥、确认美国（Virginia）或新加坡地域及模型上架情况，安装 `dashscope>=2.0.1`，并在真实美国网络复测后才能宣布云端接入通过。
- **不建议现在直接宣布“可接入大模型”**：硬件和局域网证据已足够，但云端实时语音大模型链路未实际验证，且音频桥与现有服务尚未解耦。**可以立即进入 M1（Audio Bridge 与笔记本电脑端服务）开发**，在 M1 中完成上述音频互斥与云端联调。

---

## 附录 A：证据文件索引

所有本机证据位于 `M0验证/` 下，设备临时文件位于 `/tmp/microduck-m0/`：

| 内容 | 文件（相对工作区） |
|---|---|
| M0‑A 设备只读全量探测 | `M0验证/raw/M0A-device-probe-1110.txt` |
| 混音器关键读数 | `M0验证/raw/M0A-mixer-status-1115.txt` |
| HW params | `M0验证/raw/M0A-hwparams-1120.txt` |
| 重启后状态复核 | `M0验证/raw/M0A-postboot-state-1131.txt`、`M0验证/raw/M0A-state-after-move-1450.txt` |
| 最终设备状态 | `M0验证/raw/M0-final-state-1550.txt` |
| 最终 5 s 麦克风录音 | `M0验证/evidence/mic_test.wav`（设备同路径已上传） |
| 12 s 原始麦克风录音 | `M0验证/evidence/mic_test_take3.wav` |
| 麦克风分析 | `M0验证/raw/M0B-mic-analysis-final.json`、`M0B-mic-analysis-take2.json`、`M0B-mic-analysis-take3.json` |
| 提示音 WAV（中文 TTS） | `M0验证/scripts/cue.wav` |
| 扬声器测试 WAV | `M0验证/evidence/speaker_test.wav`（24 kHz/1 s）、`speaker_test_2s.wav` |
| 扬声器播放记录 | `M0验证/raw/M0C-speaker-play-1155.txt` |
| 独占/交替/全双工测试 | `M0验证/raw/M0D-exclusive-alt-1200.txt` |
| 网络 TCP/WS 结果 | `M0验证/raw/M0E-tcp-client.json`、`M0E-ws-client.json` |
| ping 记录 | `M0验证/raw/M0E-ping-laptop-to-device-1552.txt`（有效）；`M0E-ping-device-to-laptop-1455.txt`、`M0E-ping-capability-1458.txt`（权限受限） |
| Qwen 探测 | `M0验证/raw/M0F-qwen-probe-direct-1541.jsonl`、`M0F-qwen-probe-usproxy-1541.jsonl` |
| 资源观察 | `M0验证/raw/M0G-resource-observe-1545.txt`（有效） |
| 脚本 | `M0验证/scripts/`（`probe_device.sh`、`analyze_wav.py`、`tcp_echo_*`、`ws_echo_*`、`qwen_connectivity_probe.py`、`resource_observe.sh`、`state_check.sh`、`fw_add_temp.ps1`、`fw_remove_temp.ps1`） |
| 设备源码（只读副本） | `M0验证/raw/device-src-duck_echo.py`、`audio_control.py`、`continuous_audio.py`、`speech_control.py`、`install.py` |

## 附录 B：外部参考资料

- [Alibaba Cloud Model Studio — Region and service deployment scope](https://www.alibabacloud.com/help/en/model-studio/regions)
- [Alibaba Cloud Model Studio — Qwen-Omni-Realtime WebSocket access](https://help.aliyun.com/en/model-studio/omni-realtime-websocket-access)
- [Alibaba Cloud Model Studio — Qwen-Omni-Realtime Python SDK](https://www.alibabacloud.com/help/en/model-studio/realtime-websocket-python-sdk-qwen-omni-realtime)
- [阿里云百炼 — 地域及接入域名（美国 弗吉尼亚）](https://help.aliyun.cn/zh/model-studio/usa-virginia-global)

> 本文档仅记录 2026-12-17 实测与当时官方文档；未打印、保存或伪造任何 API Key、Workspace ID 或认证头。
