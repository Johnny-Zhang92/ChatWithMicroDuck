"""Offline SDK contract check for the M1.1 Qwen-Audio-Realtime path.

No network connection is opened.  Uses placeholder credentials to construct a
dashscope Client/RealtimeSession (construction is local), then captures the
session.update wire event produced by our provider's PTT options.  Also reports
the package version, protocol selection and masked endpoint template.
"""
from __future__ import annotations

import importlib.metadata
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import dashscope  # noqa: E402

from app.config import Settings  # noqa: E402
from app.providers.qwen_realtime import QwenRealtimeProvider  # noqa: E402


def main() -> int:
    settings = Settings(
        qwen_api_key="offline-placeholder-key",
        qwen_workspace_id="offline-placeholder-workspace",
        qwen_model="qwen-audio-3.1-realtime-flash",
        qwen_region="cn-beijing",
        qwen_voice="longanqian_v3.1",
        qwen_instructions="offline contract placeholder",
    )
    provider = QwenRealtimeProvider(settings)
    status = provider.status()
    client = dashscope.Client(
        api_key="offline-placeholder-key",
        workspace="offline-placeholder-workspace",
        region="cn-beijing",
    )
    session = client.audio.realtime.connect(
        model=settings.qwen_model,
        workspace=settings.qwen_workspace_id,
    )
    captured: dict = {}
    session.send_event = lambda event: captured.update(event)  # type: ignore[method-assign]
    session.update_session(**provider._session_update_options())
    result = {
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "offline_contract_only": True,
        "network_attempted": False,
        "placeholder_credentials_used": True,
        "dashscope_version": importlib.metadata.version("dashscope"),
        "provider_status_available_under_placeholders": status["available"],
        "provider_endpoint_template": status["details"]["endpoint_template"],
        "provider_format": {
            "input": status["details"]["input"],
            "output": status["details"]["output"],
        },
        "sdk_session_protocol": session._protocol,
        "session_update_wire": captured,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
