# AGENTS.md — working rules for this repository

This is the Microduck AI Companion M1 / M1.1 project. Read this before changing code, and
read `docs/M1_Architecture.md`, `shared/protocol.md`, `docs/deployment.md`,
`docs/M1_1_Qwen_Realtime_Validation_Report.md`, and the M0 report
(`docs/M0_Validation_Report.md`) for context and hardware facts.

## Hard boundaries (M0/M1 + 2026-12-25 approved safe-skill extension)

- Do **not** reflash the Microduck, upgrade firmware, or modify servo calibration.
- The only robot actions approved for this companion are the safe, non-locomotion skills
  in `backend/app/core/robot_skills.py` and `device/audio_bridge/robot_skills.py`:
  `quack`, `nod`, `shake_head`, `look_forward` and backend-orchestrated
  `look_at_person` (clamped `robot.head` targets). Do **not** add walking, standing,
  sitting, kicking, rolling, gamepad/teleop passthrough, autonomous navigation, direct
  motor commands, or policy/power changes. The model must never receive a raw
  `robot.*`/`robotctl` call.
- Do **not** stop, restart, modify or reconfigure `robotd`, `padd`, `mediad`, `duck-echo`
  or their systemd units/enablement. Do not change ALSA mixer controls.
- Device-side skill execution is restricted to `device/audio_bridge/robot_skills.py`:
  `robot.head` notifications for the clamped gestures/targets and `robot.sound` with
  `tag=chirp` for quack, after read-only `robot.policies`/`robot.busStatus` checks. It
  must never call `robot.enable`, `robot.init`, `robot.do`, `robot.stop` or any policy/
  movement method. Head skills must be refused unless the robot is already upright,
  homed, torque-confirmed, not sitting and already running its walking policy; the
  bridge never starts a policy. Every gesture ends at the centre head target and
  disconnect/shutdown tries to centre if the bridge moved the head.
- `duck-echo` may only be queried with read-only `{"method":"status"}` on
  `/run/duck-echo/control.sock`. Never call `set`, `microphone` or any mutating method.
  If `listening=true`/`music=true`/status unreadable, the bridge must refuse. Safe skills
  apply the same read-only gate before touching head/audio.
- During capture/playback the Audio Bridge is the sole owner of `/dev/snd`; never add
  another process that opens microphone/speaker. The one approved exception is the
  brief `robot.sound {tag:"chirp"}` quack, only while the bridge reports audio IDLE and
  duck-echo is idle; it must never overlap capture/playback. Do not add any other audio
  path.
- No global Python package installs. Backend deps live in `backend/.venv`; web deps in
  `web/node_modules`. Do **not** add pip/system dependencies to the Microduck; its bridge
  must stay standard library + existing PyYAML.
- Never print, log, commit or include in reports: API keys, the device token, passwords,
  auth headers. `.env`, `device/config/config.yaml`, `data/`, `logs/`, `web/dist/`,
  `web/node_modules/`, `.venv/` are git-ignored.
- Never persist user audio by default. Debug recording is opt-in via
  `DEBUG_RECORD_AUDIO=true`, lives under `data/debug_audio/`, and is pruned.
- Do not add inbound listeners/ports on the Microduck. The bridge still connects out to
  the laptop. The approved `look_at_person` tool reads the device's existing mediad
  `/frame` endpoint (TCP 8080) from the laptop; frames are processed in memory and are
  never written or logged. No face embedding/identity data is produced or stored; the
  skill only moves the head toward a detected face and does not know who is speaking.
- Any firewall, sudo or system-service change must be explicitly approved by the user
  first. A dedicated M1 rule `Microduck-M1-Backend-8000` (TCP 8000, remote 192.168.1.111,
  Private) is the only required host change; do not reuse the M0 rule (18080–18081).
- M1.1 real Qwen-Audio-Realtime sessions are **BLOCKED** without `DASHSCOPE_API_KEY`,
  `QWEN_WORKSPACE_ID`, `QWEN_MODEL` (and a confirmed region/model). Never fabricate success;
  report BLOCKED with reasons. Only the official Qwen-Audio-Realtime regions
  `cn-beijing` and `ap-southeast-1` are allowed; `us-east-1` is rejected. Supported
  M1.1 models are `qwen-audio-3.1-realtime-flash` (start here) and
  `qwen-audio-3.1-realtime-plus`.

## Architecture rules

- `device/audio_bridge` does audio + transport + read-only duck-echo gating plus the
  allow-listed safe-skill executor in `device/audio_bridge/robot_skills.py` (see hard
  boundaries above). Do not import backend packages or add other robot control.
- Transport is fixed for M1: WebSocket, 24 kHz / mono / S16_LE / 20 ms frames
  (960 PCM bytes), 4-byte big-endian sequence header, JSON envelope v1. Keep
  `shared/protocol.md` and `app/models/events.py` + `device/audio_bridge/main.py` in sync.
- The microphone startup transient (first 300 ms) is discarded in the capture worker
  **before** `audio.capture.ready`; the UI must only show "请开始说话" after that event.
  The right channel (index 1) is the only valid microphone channel.
- Only one PTT turn at a time per session; all ALSA resources are released on stop,
  error, and WebSocket loss. `SessionManager` owns turn state; `AudioRouter` validates
  sequence numbers and byte limits.
- MockProvider must not emit `transcript.*` and must label all text/audio `simulated`.
- QwenRealtimeProvider must keep its `blockers()`/status truthful; only call the SDK when
  credentials and model/region are configured. The provider targets the official
  Qwen-Audio-Realtime protocol: PTT (`turn_detection=null`), 16 kHz PCM16 mono input
  (resampled from the device's 24 kHz inside the provider, anti-alias FIR), 24 kHz PCM16
  mono output. Never bypass the resampler or accept an unsupported region/model.
- Qwen Function Calling is limited to the five safe-skill definitions. The provider
  emits `provider.tool.calls` only at `response.done` and never emits
  `response.completed` for that intermediate response. `SessionManager` validates names/
  arguments, runs at most 4 tool calls per response and 4 tool rounds per turn, drains
  any preamble audio before side effects, and sends `function_call_output` + a
  follow-up `response.create`. Tool failures are returned to the model and must be
  reported truthfully; the model must never claim an action that was refused.
- `look_at_person` uses `backend/app/core/vision.py` in the backend venv only (OpenCV
  headless + numpy + YuNet model under `backend/assets/vision/`). It never adds
  device dependencies. The device camera URL defaults to the connected device's LAN
  peer on existing mediad port 8080; `MICRODUCK_CAMERA_URL` can override it.
- The Web Console may offer MockProvider as an explicit engineering fallback when Qwen is
  offline/BLOCKED. Mock must always remain visibly labelled as simulated; do not change
  M1-Core PTT/ALSA/protocol behavior for this.

## Commands

```powershell
# backend tests (current suite; includes Function Calling and safe-skill tests)
cd backend
.\.venv\Scripts\python.exe -m pytest -q

# device DSP + safe-skill tests — can run on laptop or on the Microduck
cd device
python -m unittest discover -s tests

# live integration (requires running backend + Audio Bridge + device online)
python tests\integration\m1_ui_client_test.py --turns 20 --hold 0.8
python tests\integration\web_e2e.py --hold 0.8   # uses installed Chrome via Playwright

# Qwen-Audio-Realtime stage-1 smoke test (no Microduck); prints BLOCKED and exits 2
# without network access when local credentials/model are missing.
backend\.venv\Scripts\python.exe tests\integration\qwen_smoke_test.py --wav tests\integration\assets\qwen_smoke_zh.wav

# Qwen Function Calling provider smoke (no Microduck motion; synthetic tool output)
backend\.venv\Scripts\python.exe tests\integration\qwen_skill_smoke.py --wav tests\integration\assets\qwen_skill_nod_zh.wav --out docs\evidence\qwen-tools-smoke-nod-v2.json

# Live PTT loop (laptop plays a fresh synthetic WAV into the Microduck microphone)
backend\.venv\Scripts\python.exe tests\integration\qwen_voice_loop.py --provider qwen --wav tests\integration\assets\qwen_skill_nod_zh.wav --out docs\evidence\qwen-safe-skill-nod-live.json

# build frontend
cd web
pnpm build
```

## Deployment / runtime facts

- Backend: `cd backend && ..\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000`.
  Env is loaded from `backend/.env` (or project `.env`). `AI_PROVIDER=mock` is the default.
- Qwen env: `DASHSCOPE_API_KEY`, `QWEN_WORKSPACE_ID`, `QWEN_REGION` (`cn-beijing` or
  `ap-southeast-1`), `QWEN_MODEL` (`qwen-audio-3.1-realtime-flash` / `...-plus`), optional
  `QWEN_VOICE`, `QWEN_INSTRUCTIONS`; optional `MICRODUCK_CAMERA_URL` for look_at_person.
  Keep them only on the laptop backend; never send the API key to the frontend/device/
  logs. Local `.env` has real Qwen credentials (do not print/read their values); gate
  real cloud tests on `status().available`, not on stale BLOCKED notes, and never claim
  success without observed events.
- Device: deployed at `/home/radxa/microduck-ai-companion/device`, run as `radxa` user:
  `python3 -u -m audio_bridge.main --config /home/radxa/microduck-ai-companion/device/config/config.yaml`
  (foreground; no systemd unit; logs under `/home/radxa/microduck-ai-companion/logs/`).
- Network observed in tests: on 2026-12-17 laptop `192.168.1.110`, Microduck
  `192.168.1.111`; on 2026-12-18 the laptop's DHCP address changed to `192.168.1.107`
  (device config was updated to `ws://192.168.1.107:8000/ws/device`). If the laptop IP
  changes, update `server.url` in the device config and restart the Audio Bridge; if the
  Microduck IP changes, also update the firewall rule's remote address. Prefer DHCP
  reservations/stable hostnames.
- Frontend is served by FastAPI from `web/dist` at `/`; `/ws/ui` is the same origin.

## Style

- Python: stdlib typing, dataclasses, small modules, explicit error handling. No new
  third-party deps on the device. Use Chinese only in user-facing strings/docs; code and
  logs use concise English (UI strings are Chinese).
- Keep secrets out of `repr`/logs; `Settings`/`DeviceConfig` use `repr=False` for tokens.
- After changing backend/device behavior, run both test suites, rebuild the web if
  touched, and re-run at least one live PTT turn; update docs/evidence and the M1 report.
