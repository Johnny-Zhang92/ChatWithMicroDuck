# M1 / M1.1 integration tests (live hardware + Qwen smoke)

These scripts exercise the real Microduck (AIC3104 microphone + speaker) through
the running backend. They are not unit tests; start the backend and the Audio
Bridge first (see `docs/deployment.md`).

| Script | What it does |
|---|---|
| `m1_ui_client_test.py` | Connects to `/ws/ui` like the Web Console, sends `ptt.start`, waits for `audio.capture.ready`, holds, sends `ptt.stop`, then waits for the Mock/Qwen response and playback completion. `--turns 20 --hold 0.8` is the acceptance loop used for the 20-record/20-playback evidence. |
| `web_e2e.py` | Real headless Chrome (Playwright + installed Chrome) opens the Web Console, selects the requested provider explicitly (default `mock`), holds the PTT button with the mouse, then does a second turn with the Space key, checks the conversation entries, writes screenshots + `docs/evidence/m1-web-e2e.json`. |
| `web_ui_e2e.py` | Revised-console acceptance: checks page/WebSocket/device state, Qwen configuration vs live-session state (start/stop via the UI), provider option switching, mouse + Space PTT with Mock playback, stable conversation entries, real analytics, end-session states, intentional offline/reconnect and mobile overflow. Writes `docs/evidence/ui-upgrade-e2e.json` and `ui-*.png`. |
| `hold_ptt.py` | Presses and holds PTT for N seconds; used with a backend restart to prove the device releases ALSA and stops `arecord`/`aplay` when the WebSocket drops. |
| `web_provider_fallback.py` | Browser check for a backend whose default provider is unavailable Qwen: the UI must show Qwen offline/BLOCKED, auto-select MockProvider (simulated), show the fallback warning and disable the Qwen option. Evidence: `docs/evidence/m1_1-ui-qwen-fallback.json` / `.png`. |
| `qwen_smoke_test.py` | Stage-1 Qwen-Audio-Realtime smoke test without Microduck (backend venv): checks config first; prints `BLOCKED` + exits 2 and opens no network if credentials/model are missing. With config, runs connect → `session.created` → `session.updated` → audio upload (24k→16k inside provider) → commit/response.create → text/audio/done, saving timings, bytes, events and errors. |
| `assets/qwen_smoke_zh.wav` / `qwen_smoke_en.wav` | Fresh 2026-12-18 24 kHz mono S16_LE synthetic test phrases (not M0 recordings); used only by the smoke test. |

## M1.1 Qwen status (2026-12-18)

- Local `backend/.env` has no `DASHSCOPE_API_KEY`, `QWEN_WORKSPACE_ID` or
  `QWEN_MODEL`; the stage-1 smoke test therefore recorded **BLOCKED** with
  `network_attempted: false` (`docs/evidence/m1_1-qwen-smoke-blocked.json`).
  No real Qwen handshake, transcript, answer audio or 20-turn Qwen loop was run.
- Offline checks passed: `docs/evidence/m1_1-offline-sdk-wire.json` (dashscope
  2.1.6 protocol `qwen_audio`, Beijing workspace URL, PTT `session.update`
  wire fields) and `docs/evidence/m1_1-resampler-metrics.json` (24k→16k
  duration/frame/attenuation/clipping checks).
- Browser fallback check passed: `docs/evidence/m1_1-ui-qwen-fallback.json`.

## Recorded results (2026-12-17)

- 20 consecutive turns: `logs/m1-ui-20turns.log`, summarized in
  `docs/evidence/m1-20turns-summary.json` — 20/20 completed, 0 errors,
  capture 0.66–0.80 s per turn, Mock playback 3.603 s (181 frames), first
  text 134–169 ms, first audio 211–261 ms.
- Browser: `docs/evidence/m1-web-e2e.json`, screenshots
  `docs/evidence/m1-web-01-online.png`, `m1-web-02-turn1-done.png`,
  `m1-web-03-turn2-keyboard.png`; mouse and keyboard turns both passed,
  no console/page errors.
- Backend restart / WebSocket loss: device reconnected automatically
  (exponential backoff 1→2→4→8 s; no manual restart of the bridge);
  during an active capture the bridge logged
  `disconnected; local audio resources released`, `arecord` disappeared and
  both ALSA PCM subdevices were `closed`.
- Real Wi‑Fi blackout (e.g. turning Wi‑Fi off) was not performed: it would
  modify the device network state and was outside M0/M1 safety scope. The
  tested triggers were backend/WebSocket loss and process restart.

## Running

```powershell
# terminal 1: backend venv
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000   # cwd: backend

# terminal 2: on the Microduck (radxa user, no sudo)
cd /home/radxa/microduck-ai-companion/device
python3 -m audio_bridge.main --config /home/radxa/microduck-ai-companion/device/config/config.yaml

# laptop
python tests\integration\m1_ui_client_test.py --turns 20 --hold 0.8
python tests\integration\web_e2e.py --provider mock --hold 0.8
python tests\integration\web_ui_e2e.py

# Qwen stage-1 smoke (backend venv; no Microduck; prints BLOCKED if not configured)
backend\.venv\Scripts\python.exe tests\integration\qwen_smoke_test.py `
  --wav tests\integration\assets\qwen_smoke_zh.wav `
  --out docs\evidence\m1_1-qwen-smoke-zh.json
```

The backend binds `0.0.0.0:8000`; the Windows firewall must allow only the
Microduck IP to reach TCP 8000 (dedicated M1 rule, not the M0 rule). See
`docs/deployment.md`.
