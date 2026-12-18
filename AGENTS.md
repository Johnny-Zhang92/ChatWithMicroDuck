# AGENTS.md — working rules for this repository

This is the Microduck AI Companion M1 / M1.1 project. Read this before changing code, and
read `docs/M1_Architecture.md`, `shared/protocol.md`, `docs/deployment.md`,
`docs/M1_1_Qwen_Realtime_Validation_Report.md`, and the M0 report
(`docs/M0_Validation_Report.md`) for context and hardware facts.

## Hard boundaries (from M0/M1 task orders)

- Do **not** reflash the Microduck, upgrade firmware, modify servo calibration, or issue
  robot motion commands.
- Do **not** stop, restart, modify or reconfigure `robotd`, `padd`, `mediad`, `duck-echo`
  or their systemd units/enablement. Do not change ALSA mixer controls.
- `duck-echo` may only be queried with read-only `{"method":"status"}` on
  `/run/duck-echo/control.sock`. Never call `set`, `microphone` or any mutating method.
  If `listening=true`/`music=true`/status unreadable, the bridge must refuse.
- The Audio Bridge is the only owner of `/dev/snd` when it runs; the device is exclusive.
  Never add a second process that opens the microphone/speaker.
- No global Python package installs. Backend deps live in `backend/.venv`; web deps in
  `web/node_modules`. Do **not** add pip/system dependencies to the Microduck; its bridge
  must stay standard library + existing PyYAML.
- Never print, log, commit or include in reports: API keys, the device token, passwords,
  auth headers. `.env`, `device/config/config.yaml`, `data/`, `logs/`, `web/dist/`,
  `web/node_modules/`, `.venv/` are git-ignored.
- Never persist user audio by default. Debug recording is opt-in via
  `DEBUG_RECORD_AUDIO=true`, lives under `data/debug_audio/`, and is pruned.
- No inbound listeners on the Microduck. The device connects out to the laptop.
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

- `device/audio_bridge` must only do audio + transport + read-only duck-echo gating.
  Do not import backend packages or robot control.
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
  mono output. Never bypass the resampler or accept an unsupported region/model. Real
  sessions have not been tested (BLOCKED).
- The Web Console may offer MockProvider as an explicit engineering fallback when Qwen is
  offline/BLOCKED. Mock must always remain visibly labelled as simulated; do not change
  M1-Core PTT/ALSA/protocol behavior for this.

## Commands

```powershell
# backend tests (30)
cd backend
.\.venv\Scripts\python.exe -m pytest -q

# device DSP tests (10) — can run on laptop or on the Microduck
cd device
python -m unittest discover -s tests

# live integration (requires running backend + Audio Bridge + device online)
python tests\integration\m1_ui_client_test.py --turns 20 --hold 0.8
python tests\integration\web_e2e.py --hold 0.8   # uses installed Chrome via Playwright

# Qwen-Audio-Realtime stage-1 smoke test (no Microduck); prints BLOCKED and exits 2
# without network access when local credentials/model are missing.
backend\.venv\Scripts\python.exe tests\integration\qwen_smoke_test.py --wav tests\integration\assets\qwen_smoke_zh.wav

# build frontend
cd web
pnpm build
```

## Deployment / runtime facts

- Backend: `cd backend && ..\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000`.
  Env is loaded from `backend/.env` (or project `.env`). `AI_PROVIDER=mock` is the default.
- Qwen env: `DASHSCOPE_API_KEY`, `QWEN_WORKSPACE_ID`, `QWEN_REGION` (`cn-beijing` or
  `ap-southeast-1`), `QWEN_MODEL` (`qwen-audio-3.1-realtime-flash` / `...-plus`), optional
  `QWEN_VOICE`, `QWEN_INSTRUCTIONS`. Keep them only on the laptop backend; never send the
  API key to the frontend/device/logs. Local `.env` currently has no Qwen credentials, so
  the provider is BLOCKED and real cloud tests must not be claimed.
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
