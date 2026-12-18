"""Real-browser M1-Core E2E: click-and-hold the PTT button on the Web Console,
capture through Microduck, MockProvider response, Microduck playback, plus one
keyboard (Space) turn. Uses the locally installed Chrome via Playwright.

The provider is explicitly selected (default: mock) so this deterministic
regression is independent of the deployment's AI_PROVIDER default (which is
QwenRealtime once credentials are configured). The selector and Mock/PTT flow
are unchanged; only the test now makes its provider explicit.

Requirements: Microduck backend on :8000, Audio Bridge connected, session stopped
before the run (so the page starts clean).
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def wait_status(page, text: str, timeout_ms: int = 12000) -> float:
    t0 = time.perf_counter()
    page.locator(".status-line", has_text=text).wait_for(state="visible", timeout=timeout_ms)
    return round((time.perf_counter() - t0) * 1000, 1)


def press_hold_mouse(page, hold_s: float) -> dict:
    button = page.locator(".ptt-button")
    box = button.bounding_box()
    if box is None:
        raise RuntimeError("PTT button has no bounding box")
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    t0 = time.perf_counter()
    ready_ms = wait_status(page, "请开始说话", 10000)
    time.sleep(hold_s)
    page.mouse.up()
    released = time.perf_counter()
    return {"ready_ms": ready_ms, "hold_ms": round((released - t0) * 1000, 1)}


def press_hold_keyboard(page, hold_s: float) -> dict:
    button = page.locator(".ptt-button")
    button.focus()
    page.keyboard.down(" ")
    t0 = time.perf_counter()
    ready_ms = wait_status(page, "请开始说话", 10000)
    time.sleep(hold_s)
    page.keyboard.up(" ")
    released = time.perf_counter()
    return {"ready_ms": ready_ms, "hold_ms": round((released - t0) * 1000, 1)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000/")
    ap.add_argument("--hold", type=float, default=0.8)
    ap.add_argument("--provider", default="mock")
    ap.add_argument("--evidence-dir", default=str(Path(__file__).resolve().parents[2] / "docs" / "evidence"))
    args = ap.parse_args()
    out_dir = Path(args.evidence_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # clean start: stop any active session (device must be idle)
    try:
        requests.post("http://127.0.0.1:8000/api/session/stop", timeout=5)
    except Exception as exc:
        print("stop session warning:", exc)

    console_errors: list[str] = []
    page_errors: list[str] = []
    result: dict = {"started_at": datetime.now().isoformat(timespec="seconds")}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME,
                                    args=["--disable-extensions", "--mute-audio"])
        page = browser.new_page(viewport={"width": 1440, "height": 1100})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.goto(args.url, wait_until="networkidle")
        page.locator(".ptt-button").wait_for(state="visible", timeout=10000)
        page.locator(".pill", has_text="Microduck：在线").wait_for(state="visible", timeout=15000)
        provider_selector = page.locator('select[aria-label="选择会话 Provider"]')
        if args.provider and provider_selector.input_value() != args.provider:
            provider_selector.select_option(args.provider)
            page.wait_for_timeout(200)
        result["provider"] = provider_selector.input_value()
        page.wait_for_timeout(500)
        result["initial_pills"] = page.locator(".pills").inner_text()
        result["initial_status"] = page.locator(".status-line").inner_text()
        page.screenshot(path=str(out_dir / "m1-web-01-online.png"), full_page=True)

        # ---- turn 1: mouse press & hold ----
        before_assistant = page.locator(".entry-assistant").count()
        mouse_info = press_hold_mouse(page, args.hold)
        # recording happened; wait for the assistant text and return to IDLE
        page.locator(".entry-assistant", has_text="模拟回答").first.wait_for(state="visible", timeout=15000)
        page.locator(".ptt-main", has_text="按住说话").wait_for(state="visible", timeout=20000)
        page.wait_for_timeout(300)
        result["mouse_turn"] = {
            **mouse_info,
            "assistant_entries_after": page.locator(".entry-assistant").count(),
            "status_after": page.locator(".status-line").inner_text(),
            "last_assistant_text": page.locator(".entry-assistant").last.inner_text(),
        }
        page.screenshot(path=str(out_dir / "m1-web-02-turn1-done.png"), full_page=True)

        # ---- turn 2: keyboard Space press & hold ----
        before2 = page.locator(".entry-assistant").count()
        kb_info = press_hold_keyboard(page, args.hold)
        page.wait_for_function(
            "n => document.querySelectorAll('.entry-assistant').length > n", arg=before2, timeout=20000
        )
        page.locator(".ptt-main", has_text="按住说话").wait_for(state="visible", timeout=20000)
        page.wait_for_timeout(300)
        result["keyboard_turn"] = {
            **kb_info,
            "assistant_entries_before": before2,
            "assistant_entries_after": page.locator(".entry-assistant").count(),
            "status_after": page.locator(".status-line").inner_text(),
            "last_assistant_text": page.locator(".entry-assistant").last.inner_text(),
        }
        page.screenshot(path=str(out_dir / "m1-web-03-turn2-keyboard.png"), full_page=True)
        result["console_errors"] = console_errors
        result["page_errors"] = page_errors
        browser.close()
    result["finished_at"] = datetime.now().isoformat(timespec="seconds")
    (out_dir / "m1-web-e2e.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    ok = (
        result["mouse_turn"]["assistant_entries_after"] > before_assistant
        and result["keyboard_turn"]["assistant_entries_after"] > result["keyboard_turn"]["assistant_entries_before"]
        and not page_errors
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
