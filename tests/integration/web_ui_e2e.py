"""Real-Chrome acceptance test for the CES neon Web Console.

Exercises the presentation work without changing backend/protocol/PTT rules:
- page, WebSocket and Microduck online state;
- QwenRealtime config vs live-session state (start/stop via the UI);
- explicit MockProvider selection for deterministic PTT playback;
- mouse and Space PTT using the real Microduck;
- stable assistant entries, real analytics and conversation placeholders;
- provider switching, end-session states, intentional offline/reconnect display;
- screenshots and a JSON evidence file.

Run with the backend on :8000, Audio Bridge connected and the device idle.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BASE = "http://127.0.0.1:8000"


def api_session() -> dict:
    return requests.get(f"{BASE}/api/session", timeout=5).json()


def wait_inactive(timeout_s: float = 8.0) -> bool:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        try:
            if not api_session().get("active"):
                return True
        except Exception:
            pass
        time.sleep(0.25)
    return False


def wait_status(page, text: str, timeout_ms: int = 12000) -> float:
    t0 = time.perf_counter()
    page.locator(".status-line", has_text=text).wait_for(state="visible", timeout=timeout_ms)
    return round((time.perf_counter() - t0) * 1000, 1)


def wait_assistant_count(page, before: int, timeout_ms: int = 20000) -> None:
    page.wait_for_function(
        "n => document.querySelectorAll('.entry-assistant.live').length === 0 "
        "&& document.querySelectorAll('.entry-assistant').length > n",
        arg=before,
        timeout=timeout_ms,
    )


def press_hold_mouse(page, hold_s: float) -> dict:
    button = page.locator(".ptt-button")
    box = button.bounding_box()
    if box is None:
        raise RuntimeError("PTT button has no bounding box")
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    t0 = time.perf_counter()
    ready_ms = wait_status(page, "请开始说话", 10000)
    recording_waveforms = page.locator(".waveform-recording").count()
    time.sleep(hold_s)
    page.mouse.up()
    released = time.perf_counter()
    return {
        "ready_ms": ready_ms,
        "hold_ms": round((released - t0) * 1000, 1),
        "recording_waveforms": recording_waveforms,
    }


def press_hold_keyboard(page, hold_s: float) -> dict:
    button = page.locator(".ptt-button")
    button.focus()
    page.keyboard.down(" ")
    t0 = time.perf_counter()
    ready_ms = wait_status(page, "请开始说话", 10000)
    recording_waveforms = page.locator(".waveform-recording").count()
    time.sleep(hold_s)
    page.keyboard.up(" ")
    released = time.perf_counter()
    return {
        "ready_ms": ready_ms,
        "hold_ms": round((released - t0) * 1000, 1),
        "recording_waveforms": recording_waveforms,
    }


def visible_text(page, selector: str) -> str:
    return page.locator(selector).inner_text().strip()


def metric_values(page) -> list[str]:
    return [x.strip() for x in page.locator(".metric-value").all_inner_texts()]


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=BASE + "/")
    ap.add_argument("--hold", type=float, default=0.8)
    ap.add_argument("--evidence-dir", default=str(Path(__file__).resolve().parents[2] / "docs" / "evidence"))
    args = ap.parse_args()
    out = Path(args.evidence_dir)
    out.mkdir(parents=True, exist_ok=True)

    result: dict = {
        "tool": "tests/integration/web_ui_e2e.py",
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "url": args.url,
        "browser": "Google Chrome (Playwright, headless)",
        "checks": {},
        "notes": [],
        "screenshots": [],
    }

    # Deterministic initial conditions: no active session. Never changes provider config.
    try:
        requests.post(f"{BASE}/api/session/stop", timeout=5)
    except Exception as exc:
        result["notes"].append(f"initial session.stop warning: {exc}")
    wait_inactive(4)

    console_errors: list[str] = []
    page_errors: list[str] = []
    failed = False
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                headless=True,
                executable_path=CHROME,
                args=["--disable-extensions", "--mute-audio", "--no-sandbox"],
            )
            context = browser.new_context(viewport={"width": 1440, "height": 1100})
            page = context.new_page()
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)))
            # Test-only: retain references to the page's WebSockets so the
            # disconnect test can close the live connection after blocking
            # reconnects.  Production code is untouched.
            page.add_init_script(
                """
                (() => {
                  const NativeWS = window.WebSocket;
                  if (!NativeWS || NativeWS.__microduckTestWrapped) return;
                  function TestWebSocket(url, protocols) {
                    const ws = protocols === undefined ? new NativeWS(url) : new NativeWS(url, protocols);
                    window.__microduckTestWebSockets = window.__microduckTestWebSockets || [];
                    window.__microduckTestWebSockets.push(ws);
                    return ws;
                  }
                  TestWebSocket.prototype = NativeWS.prototype;
                  for (const key of ['CONNECTING', 'OPEN', 'CLOSING', 'CLOSED']) {
                    TestWebSocket[key] = NativeWS[key];
                  }
                  window.WebSocket = TestWebSocket;
                })();
                """
            )

            page.goto(args.url, wait_until="networkidle")
            page.locator(".ptt-button").wait_for(state="visible", timeout=15000)
            page.locator(".pill", has_text="Microduck：在线").wait_for(state="visible", timeout=15000)
            page.locator(".provider-row[data-provider='qwen']").wait_for(state="visible", timeout=15000)
            page.wait_for_timeout(500)

            # ---------- initial shell ----------
            initial = {
                "title": page.title(),
                "pills": visible_text(page, ".pills"),
                "status": visible_text(page, ".status-line"),
                "welcome": visible_text(page, "#voice-welcome"),
                "provider_rows": page.locator(".provider-row").all_inner_texts(),
                "provider_picker": page.locator("select[aria-label='选择会话 Provider']").input_value(),
                "provider_picker_disabled": page.locator("select[aria-label='选择会话 Provider']").is_disabled(),
                "nav_links": page.locator(".nav-item").count(),
                "nav_hrefs": [page.locator(".nav-item").nth(i).get_attribute("href") for i in range(page.locator(".nav-item").count())],
                "analytics": metric_values(page),
                "device_card": visible_text(page, "#device"),
                "session_card": visible_text(page, ".session-card"),
            }
            result["initial"] = initial
            result["checks"]["page_loads_in_chrome"] = initial["title"].startswith("Microduck AI Companion")
            result["checks"]["websocket_connected"] = "WebSocket：已连接" in initial["pills"]
            result["checks"]["microduck_online"] = "Microduck：在线" in initial["pills"]
            result["checks"]["welcome_text"] = "你好，欢迎使用" in initial["welcome"] and "Microduck AI Companion" in initial["welcome"]
            result["checks"]["nav_sections_exist"] = all(
                page.locator(href).count() == 1 for href in initial["nav_hrefs"] if href
            )
            qwen_row_initial = next((r for r in initial["provider_rows"] if r.startswith("QwenRealtime")), "")
            result["checks"]["qwen_config_not_live"] = "配置完整" in qwen_row_initial and "未连接" in qwen_row_initial and "会话已连接" not in qwen_row_initial
            result["checks"]["mock_marked_simulated"] = any("MockProvider" in r and "模拟" in r for r in initial["provider_rows"])
            result["checks"]["initial_selector_qwen"] = initial["provider_picker"] == "qwen"
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(out / "ui-01-overview.png"), full_page=True)
            result["screenshots"].append("ui-01-overview.png")

            # Navigation is a real single-page anchor set; click one and check the hash.
            page.locator(".nav-item", has_text="设备状态").click()
            page.wait_for_timeout(200)
            result["checks"]["nav_anchor_works"] = page.evaluate("location.hash") == "#device"
            page.locator(".nav-item", has_text="总览").click()
            page.evaluate("window.scrollTo(0, 0)")

            # ---------- QwenRealtime selection + live session state ----------
            page.get_by_role("button", name="开始会话").click()
            page.locator(".provider-row[data-provider='qwen'][data-live='true']").wait_for(state="visible", timeout=30000)
            page.locator(".pill", has_text="会话：").wait_for(state="visible", timeout=10000)
            page.wait_for_timeout(250)
            qwen_active = {
                "pills": visible_text(page, ".pills"),
                "provider_row": visible_text(page, ".provider-row[data-provider='qwen']"),
                "session_card": visible_text(page, ".session-card"),
                "provider_selector_disabled": page.locator("select[aria-label='选择会话 Provider']").is_disabled(),
                "api_session": api_session(),
            }
            result["qwen_active"] = qwen_active
            result["checks"]["qwen_start_connects"] = "会话已连接" in qwen_active["provider_row"] and bool(qwen_active["api_session"].get("active")) and qwen_active["api_session"].get("provider") == "qwen"
            result["checks"]["qwen_live_picker_locked"] = qwen_active["provider_selector_disabled"]
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(out / "ui-02-qwen-connected.png"), full_page=True)
            result["screenshots"].append("ui-02-qwen-connected.png")

            page.get_by_role("button", name="结束会话").click()
            page.locator(".provider-row[data-provider='qwen'][data-live='false']").wait_for(state="visible", timeout=10000)
            wait_inactive(6)
            page.locator("select[aria-label='选择会话 Provider']").wait_for(state="visible", timeout=5000)
            result["checks"]["qwen_end_disconnects"] = not api_session().get("active")
            page.wait_for_timeout(200)

            # Provider option switching works after the session ends.
            selector = page.locator("select[aria-label='选择会话 Provider']")
            selector.select_option("mock")
            result["checks"]["select_mock_option"] = selector.input_value() == "mock"
            selector.select_option("qwen")
            result["checks"]["select_qwen_option"] = selector.input_value() == "qwen"
            selector.select_option("mock")
            page.wait_for_timeout(200)

            # ---------- mouse PTT with MockProvider (deterministic playback) ----------
            before = page.locator(".entry-assistant").count()
            mouse_info = press_hold_mouse(page, args.hold)
            playback_waveforms = 0
            try:
                page.locator(".waveform-playing").first.wait_for(state="visible", timeout=10000)
                playback_waveforms = page.locator(".waveform-playing").count()
            except Exception as exc:
                result["notes"].append(f"playback waveform class not observed: {exc}")
            wait_assistant_count(page, before)
            page.locator(".ptt-main", has_text="按住说话").wait_for(state="visible", timeout=20000)
            page.wait_for_timeout(300)
            api_after_mouse = api_session()
            mouse_turn = {
                **mouse_info,
                "playback_waveforms": playback_waveforms,
                "assistant_entries_after": page.locator(".entry-assistant").count(),
                "status_after": visible_text(page, ".status-line"),
                "last_assistant_text": page.locator(".entry-assistant").last.inner_text(),
                "analytics": metric_values(page),
                "voice_input_notes": page.locator(".entry-voice-submitted").count(),
                "api_session": {
                    "active": api_after_mouse.get("active"),
                    "turns_completed": api_after_mouse.get("turns_completed"),
                    "last_turn": api_after_mouse.get("last_turn"),
                },
            }
            result["mouse_turn"] = mouse_turn
            result["checks"]["mouse_ptt_ready"] = mouse_info["ready_ms"] > 0
            result["checks"]["recording_waveform_linked"] = mouse_info["recording_waveforms"] > 0
            result["checks"]["playback_waveform_linked"] = playback_waveforms > 0
            result["checks"]["mouse_turn_answer"] = mouse_turn["assistant_entries_after"] > before
            result["checks"]["mock_playback_happened"] = bool(
                ((api_after_mouse.get("last_turn") or {}).get("playback_seconds") or 0) > 0
            )
            result["checks"]["no_fake_user_transcript"] = mouse_turn["voice_input_notes"] > 0
            result["checks"]["analytics_populated"] = any(v != "—" for v in mouse_turn["analytics"][:4])

            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(out / "ui-03-conversation-full.png"), full_page=True)
            result["screenshots"].append("ui-03-conversation-full.png")
            page.locator("#conversations").scroll_into_view_if_needed()
            page.wait_for_timeout(250)
            page.screenshot(path=str(out / "ui-03-conversation-view.png"))
            result["screenshots"].append("ui-03-conversation-view.png")

            # Debug disclosure opens and shows session telemetry (native details).
            page.locator(".debug-summary").click()
            page.locator(".debug-panel[open]").wait_for(state="visible", timeout=3000)
            result["checks"]["debug_details_open"] = page.locator(".debug-panel[open]").count() == 1
            result["debug_text"] = visible_text(page, ".debug-panel")
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(out / "ui-04-debug-open.png"), full_page=True)
            result["screenshots"].append("ui-04-debug-open.png")
            page.locator(".debug-summary").click()

            # ---------- keyboard Space PTT ----------
            before2 = page.locator(".entry-assistant").count()
            kb_info = press_hold_keyboard(page, args.hold)
            wait_assistant_count(page, before2)
            page.locator(".ptt-main", has_text="按住说话").wait_for(state="visible", timeout=20000)
            page.wait_for_timeout(300)
            api_after_kb = api_session()
            keyboard_turn = {
                **kb_info,
                "assistant_entries_before": before2,
                "assistant_entries_after": page.locator(".entry-assistant").count(),
                "status_after": visible_text(page, ".status-line"),
                "last_assistant_text": page.locator(".entry-assistant").last.inner_text(),
                "analytics": metric_values(page),
                "api_session": {
                    "active": api_after_kb.get("active"),
                    "turns_completed": api_after_kb.get("turns_completed"),
                    "last_turn": api_after_kb.get("last_turn"),
                },
            }
            result["keyboard_turn"] = keyboard_turn
            result["checks"]["keyboard_ptt_ready"] = kb_info["ready_ms"] > 0
            result["checks"]["keyboard_turn_answer"] = keyboard_turn["assistant_entries_after"] > before2
            result["checks"]["analytics_after_second_turn"] = any(v != "—" for v in keyboard_turn["analytics"][:4])
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(out / "ui-05-conversation-two-turns.png"), full_page=True)
            result["screenshots"].append("ui-05-conversation-two-turns.png")

            # ---------- end session ----------
            page.get_by_role("button", name="结束会话").click()
            page.locator(".session-card .status-chip", has_text="已结束").wait_for(state="visible", timeout=10000)
            page.wait_for_timeout(250)
            result["checks"]["end_session_state"] = wait_inactive(6) and "已结束" in visible_text(page, ".pills")
            result["checks"]["ended_status_copy"] = "会话已结束" in visible_text(page, ".status-line")
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(out / "ui-06-session-ended.png"), full_page=True)
            result["screenshots"].append("ui-06-session-ended.png")

            # ---------- intentional offline / reconnect display ----------
            errors_before_offline = len(console_errors)
            page.evaluate("window.scrollTo(0, 0)")
            context.set_offline(True)
            page.evaluate(
                "() => { for (const ws of (window.__microduckTestWebSockets || [])) {"
                "  try { if (ws.readyState === 1) ws.close(); } catch (_) {}"
                "} }"
            )
            page.locator(".pill").filter(has_text=re.compile("WebSocket：(连接中|已断开)")).first.wait_for(
                state="visible", timeout=12000
            )
            page.locator(".status-line").filter(has_text=re.compile("连接|离线")).first.wait_for(
                state="visible", timeout=12000
            )
            offline_state = {
                "pills": visible_text(page, ".pills"),
                "status": visible_text(page, ".status-line"),
            }
            result["offline"] = offline_state
            result["checks"]["offline_state_visible"] = "WebSocket：已连接" not in offline_state["pills"] and (
                "断开" in offline_state["status"] or "连接中" in offline_state["status"]
            )
            page.screenshot(path=str(out / "ui-07-disconnected.png"), full_page=True)
            result["screenshots"].append("ui-07-disconnected.png")

            context.set_offline(False)
            page.locator(".pill", has_text="WebSocket：已连接").wait_for(state="visible", timeout=20000)
            page.locator(".pill", has_text="Microduck：在线").wait_for(state="visible", timeout=12000)
            page.wait_for_timeout(400)
            result["reconnected"] = {"pills": visible_text(page, ".pills"), "status": visible_text(page, ".status-line")}
            result["checks"]["reconnect_visible"] = "WebSocket：已连接" in result["reconnected"]["pills"]
            page.screenshot(path=str(out / "ui-08-reconnected.png"), full_page=True)
            result["screenshots"].append("ui-08-reconnected.png")
            result["notes"].append(
                f"intentional offline produced {len(console_errors) - errors_before_offline} browser console network message(s); expected for offline emulation"
            )

            # ---------- responsive sanity (fresh page at mobile width) ----------
            mobile_context = browser.new_context(viewport={"width": 390, "height": 844})
            mobile = mobile_context.new_page()
            mobile.goto(args.url, wait_until="networkidle")
            mobile.locator(".ptt-button").wait_for(state="visible", timeout=15000)
            mobile.wait_for_timeout(400)
            result["mobile"] = {
                "viewport": [390, 844],
                "scroll_width": mobile.evaluate("document.documentElement.scrollWidth"),
                "inner_width": mobile.evaluate("window.innerWidth"),
                "page_height": mobile.evaluate("document.documentElement.scrollHeight"),
            }
            result["checks"]["mobile_no_horizontal_overflow"] = (
                result["mobile"]["scroll_width"] <= result["mobile"]["inner_width"] + 1
            )
            mobile.screenshot(path=str(out / "ui-09-mobile.png"), full_page=True)
            result["screenshots"].append("ui-09-mobile.png")
            mobile_context.close()

            result["console_errors"] = console_errors
            result["page_errors"] = page_errors
            result["checks"]["no_page_errors"] = not page_errors
            result["checks"]["no_console_errors_before_offline"] = not console_errors[:errors_before_offline]
            context.close()
            browser.close()
    except Exception as exc:
        failed = True
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["console_errors"] = console_errors
        result["page_errors"] = page_errors
        try:
            requests.post(f"{BASE}/api/session/stop", timeout=5)
        except Exception:
            pass
    finally:
        try:
            requests.post(f"{BASE}/api/session/stop", timeout=5)
        except Exception:
            pass

    result["failed"] = failed
    result["finished_at"] = datetime.now().isoformat(timespec="seconds")
    (out / "ui-upgrade-e2e.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    required = [
        "page_loads_in_chrome",
        "websocket_connected",
        "microduck_online",
        "welcome_text",
        "nav_sections_exist",
        "qwen_config_not_live",
        "mock_marked_simulated",
        "initial_selector_qwen",
        "qwen_start_connects",
        "qwen_end_disconnects",
        "select_mock_option",
        "select_qwen_option",
        "mouse_ptt_ready",
        "recording_waveform_linked",
        "playback_waveform_linked",
        "mouse_turn_answer",
        "mock_playback_happened",
        "no_fake_user_transcript",
        "analytics_populated",
        "keyboard_ptt_ready",
        "keyboard_turn_answer",
        "debug_details_open",
        "end_session_state",
        "ended_status_copy",
        "offline_state_visible",
        "reconnect_visible",
        "mobile_no_horizontal_overflow",
        "no_page_errors",
        "no_console_errors_before_offline",
    ]
    failed_checks = [name for name in required if not result["checks"].get(name)]
    if failed_checks:
        failure = {"failed_checks": failed_checks}
        (out / "ui-upgrade-e2e.json").write_text(
            json.dumps({**result, "failure": failure}, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print("FAILED CHECKS:", failed_checks, file=sys.stderr)
        return 1
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
