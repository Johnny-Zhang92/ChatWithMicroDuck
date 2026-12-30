# 安全机器人技能（2026-12-25）

本轮在用户明确批准下，为 Microduck AI Companion 增加**不产生位移**的语音技能：
`quack`（嘎一声）、`nod`（点头）、`shake_head`（摇头）、`look_forward`（看向正前方）
和 `look_at_person`（看向当前摄像头画面里的人）。

范围仍保持“笔记本后端 + 设备 Audio Bridge”工作模式，不做设备独立运行，不开放
行走、站立、坐下、翻滚、踢腿、自主导航或手柄透传。机器人头部的动作全部交给
`robotd` 现有安全层执行，本项目只发送 `robot.head` 意图，不写舵机。

## 1. 链路

```text
用户语音
  -> Microduck Audio Bridge（采集）
  -> 笔记本 backend / Qwen-Audio-Realtime（Function Calling）
  -> backend SessionManager 校验工具名与参数
  -> DeviceManager 发送 skill.execute（现有 /ws/device JSON 通道）
  -> 设备 Audio Bridge safe-skill worker（再次白名单校验 + 只读前置检查）
  -> robotd JSON-RPC（robot.head 通知 / robot.sound）
  -> 设备 robotd 现有安全层与策略
```

`look_at_person` 由后端做视觉闭环：笔记本访问设备既有的 mediad
`GET http://<device>:8080/frame`，在内存中用 OpenCV + YuNet 找脸，再通过内部
`move_head` 技能分最多 4 次小步调整头部；`move_head` 不作为模型工具暴露。

## 2. 模型可见工具

工具定义在 `backend/app/core/robot_skills.py`，通过 Qwen `session.update.tools`
注册。模型只能看到下面五个名字；`walk`、`stand`、`sit`、`roulade`、`kick` 等都不
存在。

| 工具 | 说明 | 实际设备动作 |
|---|---|---|
| `quack` | 用户明确要求“嘎一声/叫一声”时 | `robot.sound {"tag":"chirp"}` |
| `nod` | 用户明确要求点头时 | 两次 `robot.head` 点头轨迹，结束回零位 |
| `shake_head` | 用户明确要求摇头时 | 两次 `robot.head` 摇头轨迹，结束回零位 |
| `look_forward` | 用户要求看正前方时 | `robot.head` 零位 |
| `look_at_person` | 用户要求“看看我/看向那个人”时 | 摄像头人脸检测 + 最多 4 次 `move_head` 增量转向 |

模型被要求在调用工具的那一轮先不讲话，得到工具结果后再用简短自然语言回应。
工具调用失败时，返回结果会明确带 `ok=false` 和原因，系统提示要求模型如实说明
没有执行，不能假装完成动作。

## 3. 设备侧硬性限制

设备安全技能实现位于 `device/audio_bridge/robot_skills.py`，保持标准库依赖。

- **白名单**：`quack`、`nod`、`shake_head`、`look_forward`、内部 `move_head`。
- **只读 duck-echo 门禁**：动作前查询 `{"method":"status"}`；`listening`/`music`
  为真、状态不可读时拒绝。从不调用 `set` 或任何修改方法。
- **只读 robotd 状态**：`robot.policies` 与 `robot.busStatus` 必须显示
  `phase=control`、`mode=motion`、`native.torque_state_confirmed=true`、已回中、
  未坐姿、`policy_enabled=true`。不满足即返回 `robot_not_ready`；桥接**不会**替用户
  `stand`、`init`、`enable`、`do` 或启动策略。
- **头部安全**：只使用 `robot.head` 通知；角度夹在保守范围内（`head_yaw` ±0.6、
  `head_pitch` ±0.5、`neck_pitch` ±0.25、`head_roll` ±0.4）；点头/摇头/看前方结束
  必定回零位；中断、断连、退出时如果桥接移动过头会尝试回零位。
- **quack 音频互斥**：只有桥接状态 IDLE（没有采集/播放）且 duck-echo 空闲时才发
  `robot.sound`；然后等待短促声音结束，把工具结果交回模型后才开始后续 TTS 播放。
  这避免和 Audio Bridge 的 aplay/arecord 重叠，也不新增第二套音频服务。
- **模型不接触原始 RPC**：后端/模型不能发送 `robot.*` 方法名；设备只接受上述白名单
  技能名和参数对象，`arguments` 超过大小限制拒绝。

## 4. 视觉与隐私

- 只在模型调用 `look_at_person` 时取一帧；不持续拉流，不保存图片，不写日志。
- 默认地址取设备 WebSocket 连接的对端地址：
  `http://<device-peer>:8080/frame`；可用 `MICRODUCK_CAMERA_URL` 覆盖完整 URL。
  不新增设备监听端口，不修改防火墙或 mediad 配置。
- 人脸检测只用 YuNet（`backend/assets/vision/face_detection_yunet_2026may.onnx`，
  MIT，OpenCV Model Zoo）。输出仅包含人脸框和置信度，不生成 embedding，不识别
  身份，不判断谁在说话，不存储任何生物特征。
- 后端新依赖只在 `backend/.venv`：`numpy==2.5.5`、
  `opencv-python-headless==5.0.0.93`；设备无新依赖。
- OpenCV 5 在 Windows 上遇到路径含非 ASCII 时读取 ONNX 会失败，所以
  `app/core/vision.py` 在必要时把模型权重复制到 ASCII 临时路径再加载；复制的是
  模型权重，不是摄像头帧。

## 5. 昵称

中文昵称“小嘎”，英文昵称 **Quacky**，完整身份仍是 Microduck。已写入
`backend/.env` 的 `QWEN_INSTRUCTIONS`。用户叫“小嘎”“Quacky”或“Microduck”都应
回应。

## 6. 已执行的验证（截至 2026-12-25 15:59 +08:00）

### 通过

- 后端测试：**51 passed**（含 Function Calling 事件、工具白名单、工具结果映射、
  `look_at_person` 逻辑、摄像头 URL 与模型加载、`DeviceManager` 的
  `skill.execute`/`skill.result` 关联、超时清理、错误连接隔离，以及 Qwen 会话
  中断后不再留下僵尸会话、空闲时 provider 错误结束与错误详情保留）；结果见
  `docs/evidence/safe-skills-backend-pytest.txt`。
- 设备测试：**18 tests OK**（点头/摇头/看前方前置条件、头部轨迹范围、quack 门禁、
  `move_head` 累计与夹紧、非法技能/参数拒绝、退出回零位、后台 worker 提交与回传）；
  结果见
  `docs/evidence/safe-skills-device-tests.txt`。
- 真实 Qwen Function Calling provider 冒烟（无机器人动作，工具结果明确标为
  `smoke_only`）：
  - 合成语音“请点点头。”触发 `nod`；“请嘎一声。”触发 `quack`；
  - 发送 `function_call_output` 后均收到最终 `response.completed`；
  - 最终文字如实说明动作没有执行，而不是假装完成；
  - 证据：`docs/evidence/qwen-tools-smoke-nod-v3.json`、
    `docs/evidence/qwen-tools-smoke-quack-v3.json`。
- 首版 provider 冒烟（未在提示词中要求如实报告失败）在合成失败结果下仍说
  “我点头啦”，见 `docs/evidence/qwen-tools-smoke-nod.json`；因此补充了
  “工具失败必须如实说明”的系统提示，并由 v2/v3 重测确认。
- 真实设备安全门禁（直接通过设备端 `robot_skills` 代码调 robotd，不代表经过了
  后端 WebSocket 通道）：
  - `look_forward`、`nod`、`shake_head` 在机器人未站稳时均返回
    `robot_not_ready`，没有发送任何 `robot.head`；
  - `walk` 返回 `unknown_skill`，被设备白名单拒绝；
  - `quack` 返回 `ok=true`，`robot.sound {"tag":"chirp"}` 被 robotd 接受；
  - 证据：`docs/evidence/safe-skills-device-direct.txt`。
- 视觉模型独立验证：公开样本图（未入库）检出 1 张人脸，置信度 0.909；说明
  OpenCV/YuNet/中文路径临时权重加载路径可工作。证据：
  `docs/evidence/safe-skills-vision-sample.txt`。
- 2026-12-25 15:27 真实 Qwen provider 恢复探测：合成语音触发 `nod` 工具调用，
  会话正常 `completed=true`；说明当时凭据/服务不是全局无额度。证据：
  `docs/evidence/qwen-provider-recovery-smoke-20261225.json`。
- 2026-12-25 15:57–15:58 真实用户 PTT 端到端验证：机器人已由用户用既有手柄/
  Studio 站稳并启动策略（`homed=true`、`torque_state_confirmed=true`、
  `policy_enabled=true`），用户真实语音经 Web Console PTT 进入 Qwen，再经后端和
  真实设备桥执行：
  - `nod`：15:58:08 `robot skill nod finished: ok=True`；
  - `shake_head`：15:58:17 `robot skill shake_head finished: ok=True`；
  - `look_forward`：15:58:24 `robot skill look_forward finished: ok=True`。
  用户随后确认“可以的，没问题”；本轮没有调用 `look_at_person`。证据：
  `docs/evidence/safe-skills-real-head-actions-20261225.json`。
  更早的 14:53:59 也观测到真实用户 PTT 触发 `robot skill quack finished: ok=True`。
- 设备桥协议联调：临时在笔记本 8000 端口运行仅接受 `/ws/device` 的测试 WebSocket
  服务（后端短暂停止，测试服务器不做 token 校验，只用于隔离验证），真实 Microduck
  Audio Bridge 成功连入并回复：`quack` → `ok=true`（约 904 ms，真实调用
  `robot.sound`），`nod` → `robot_not_ready`（机器人未站稳），`walk` →
  `unknown_skill`（设备侧白名单拒绝）。证明 `skill.execute` 经真实 WebSocket 进入
  设备桥、后台 worker 执行、`skill.result` 返回，且真实 quack 成功路径可用。证据：
  `docs/evidence/safe-skills-bridge-protocol.json`。测试结束后真实后端已恢复。
- 设备端 Audio Bridge 新代码已部署并重启，后端已重启并上线新工具/昵称，设备重新
  连接 `device_online=true`。

### 尚未完成 / 待用户配合

- **`look_at_person` 的真人人脸与方向校准**：15:59:14 检查时摄像头画面中未检测到
  人脸（0 张），用户当前测试的 4 轮中也未触发 `look_at_person`；需要用户站在机器人
  前方，通过 Web Console PTT 说“看看我”，检查头部是否转向人脸以及转向是否收敛。
  目前方向符号按现有 Studio/手柄映射推断（右脸→负 yaw、下脸→正 pitch），尚未
  真机目视确认。若未转向或方向相反，再按观测结果校准。
- **`look_at_person` 的真人视觉验证不能由空白帧/公开样本图替代**；公开样本验证只
  证明检测器和权重路径可工作。
- 真实用户 PTT → Qwen → 后端 → 真实设备桥 → `nod`/`shake_head`/`look_forward`
  已观测成功；真实 `quack` 也有 PTT 成功和真实桥协议成功证据。`look_at_person`
  是唯一尚未完成真机人脸验证的技能。

## 7. 已知边界

- 没有行走、站立、坐下、翻滚、踢腿、导航、手柄透传或任何策略/电源控制。
- 单麦克风无法做声源定位；“看向谁在说话”不是本功能能做到的事。`look_at_person`
  只看当前画面里最大的人脸，不判断身份，也不判断谁正在说话。
- 机器人未站稳/未启动策略时，所有头部技能都会拒绝；`quack` 不要求站立，但要求
  duck-echo 空闲且 Audio Bridge 不在采集/播放。
- 面部检测只针对当前朝向和当前帧；人脸不在视野内、被遮挡、转开或过小可能返回
  `no_person`/`person_lost`。
- M1 原有的真实 Qwen 20 轮人工质量验收与本安全技能的真机动作验收是两件事，不能
  互相替代。

## 8. 建议的用户验证步骤

1. 保持机器人周围有足够空间，确认头部可自由转动，手不要靠近头颈关节。
2. 用现有手柄/Studio 让机器人站稳、回中，并启动行走策略（不是让它走路）。
3. 打开 Web Console，按 PTT 分别说：
   - “点点头” → 应点头，可听到/看到 `robot skill nod finished` 日志后回到零位；
   - “摇摇头” → 应摇头并回正；
   - “看前面” → 头回正前方；
   - “嘎一声” → 机器人自身短促 chirp，播放结束后 AI 再回应；
   - （面对摄像头）“看看我” → 机器人转头朝向检测到的人脸，AI 不声称认出身份。
4. 若机器人没就绪，应听到 AI 说明“还没有站稳/策略没启动”，而不是假装做了动作。
5. 用户需要知道：说话期间不要按 R3 触发本地 duck-echo；否则音频门禁会拒绝技能。
