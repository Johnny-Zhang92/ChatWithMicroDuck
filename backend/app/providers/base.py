"""AI provider abstraction shared by Mock and Qwen Realtime adapters.

Unified provider output events (see app.models.events.ProviderEventType):
  transcript.partial, transcript.final,
  response.text.delta, response.audio.chunk, response.completed,
  provider.error
"""
from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from app.models.events import ProviderEvent


class ProviderUnavailable(RuntimeError):
    """Raised when a provider is not configured / not usable in this environment."""


class ProviderError(RuntimeError):
    pass


class BaseProvider(ABC):
    name: str = "base"
    simulated: bool = False

    def __init__(self) -> None:
        self._events: asyncio.Queue[ProviderEvent | None] = asyncio.Queue()
        self._closed = False
        self._session_id: str | None = None

    async def _emit(self, event: ProviderEvent) -> None:
        if self._closed:
            return
        await self._events.put(event)

    def _emit_threadsafe(self, event: ProviderEvent) -> None:
        """For SDK receiver threads: schedule a queue put on the event loop."""
        if self._closed:
            return
        loop = getattr(self, "_loop", None)
        if loop is None or loop.is_closed():
            return

        def _put() -> None:
            if not self._closed:
                self._events.put_nowait(event)

        loop.call_soon_threadsafe(_put)

    def _finish_events(self) -> None:
        if self._closed:
            return
        self._closed = True
        loop = getattr(self, "_loop", None)
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is not None:
            running.create_task(self._events.put(None))
        else:
            # called from another thread or no loop: just mark closed; the
            # consumer notices cancellation at session shutdown.
            pass

    async def receive_events(self) -> AsyncIterator[ProviderEvent]:
        while True:
            event = await self._events.get()
            if event is None:
                break
            yield event

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def start_session(self, session_id: str) -> None: ...

    @abstractmethod
    async def send_audio(self, pcm: bytes, sequence_number: int) -> None: ...

    @abstractmethod
    async def finish_input(self) -> None: ...

    async def send_tool_results(self, outputs: list[dict[str, str]]) -> None:
        """Feed function-call outputs back to a provider and continue the response.

        Only providers with Function Calling support implement this.  Tools are
        deliberately not part of the generic surface: MockProvider must never
        pretend to execute a real robot action.
        """
        raise ProviderError(f"{self.name} does not support Function Calling")

    @abstractmethod
    async def close(self) -> None: ...

    @abstractmethod
    def status(self) -> dict: ...
