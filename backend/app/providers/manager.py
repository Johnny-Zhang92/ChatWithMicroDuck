"""Provider factory and status registry."""
from __future__ import annotations

from app.config import Settings
from app.providers.base import BaseProvider, ProviderUnavailable
from app.providers.mock_provider import MockProvider
from app.providers.qwen_realtime import QwenRealtimeProvider


class ProviderManager:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._known = {"mock", "qwen"}

    def default_name(self) -> str:
        name = (self._settings.provider or "mock").lower()
        return name if name in self._known else "mock"

    def statuses(self) -> list[dict]:
        return [
            MockProvider(self._settings.mock_audio_path).status(),
            QwenRealtimeProvider(self._settings).status(),
        ]

    def status(self, name: str) -> dict:
        if name == "mock":
            return MockProvider(self._settings.mock_audio_path).status()
        if name == "qwen":
            return QwenRealtimeProvider(self._settings).status()
        return {"name": name, "available": False, "simulated": False,
                "reason": f"unknown provider: {name}", "details": {}}

    def create(self, name: str | None = None) -> BaseProvider:
        name = (name or self.default_name()).lower()
        if name == "mock":
            return MockProvider(self._settings.mock_audio_path)
        if name == "qwen":
            provider = QwenRealtimeProvider(self._settings)
            if not provider.status()["available"]:
                raise ProviderUnavailable(provider.status()["reason"] or "Qwen Realtime is not configured")
            return provider
        raise ProviderUnavailable(f"unknown provider: {name}")
