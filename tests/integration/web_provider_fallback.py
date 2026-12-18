#!/usr/bin/env python
"""Browser check: unavailable default Qwen provider falls back to Mock in the UI.

This test is intended for a backend started with ``AI_PROVIDER=qwen`` while the
Qwen credentials are absent (or the provider is otherwise unavailable).  It does
not open any Qwen network connection.  It verifies that the Web Console:

  * clearly shows Qwen as offline/BLOCKED;
  * auto-selects MockProvider for a new session;
  * displays the fallback warning and marks Mock as a simulated provider;
  * leaves the Qwen option disabled while it is unavailable.

Run with the laptop Python (Playwright + installed Chrome):
    python tests\\integration\\web_provider_fallback.py --url http://127.0.0.1:8010/ ^
        --out docs\\evidence\\m1_1-ui-qwen-fallback.json
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8010/")
    ap.add_argument("--out", default=str(ROOT / "docs" / "evidence" / "m1_1-ui-qwen-fallback.json"))
    ap.add_argument("--screenshot", default=str(ROOT / "docs" / "evidence" / "m1_1-ui-qwen-fallback.png"))
    args = ap.parse_args()

    result: dict = {"started_at": datetime.now().astimezone().isoformat(timespec="seconds"), "url": args.url}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 1100})
        console_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.goto(args.url, wait_until="networkidle")
        page.locator(".provider-warning").wait_for(state="visible", timeout=15000)
        page.locator("select[aria-label='选择会话 Provider']").wait_for(state="visible", timeout=5000)
        result["warning"] = page.locator(".provider-warning").inner_text()
        result["selected_provider"] = page.locator("select[aria-label='选择会话 Provider']").input_value()
        result["options"] = page.eval_on_selector_all(
            "select[aria-label='选择会话 Provider'] option",
            "els => els.map(e => ({value: e.value, label: e.textContent, disabled: e.disabled, selected: e.selected}))",
        )
        result["provider_rows"] = page.eval_on_selector_all(
            ".provider-row", "els => els.map(e => e.innerText)"
        )
        result["device_pills"] = page.locator(".pill").all_inner_texts()
        result["status_line"] = page.locator(".status-line").inner_text()
        result["console_errors"] = console_errors
        page.screenshot(path=args.screenshot, full_page=True)
        browser.close()

    result["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    result["checks"] = {
        "warning_mentions_fallback": "已回退到" in result["warning"] and "MockProvider" in result["warning"],
        "selected_is_mock": result["selected_provider"] == "mock",
        "qwen_option_disabled": any(
            o["value"] == "qwen" and o["disabled"] for o in result["options"]
        ),
        "mock_option_enabled": any(
            o["value"] == "mock" and not o["disabled"] for o in result["options"]
        ),
        "qwen_row_offline": any("QwenRealtime" in r and ("离线" in r or "BLOCKED" in r) for r in result["provider_rows"]),
        "no_console_errors": len(console_errors) == 0,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if all(result["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
