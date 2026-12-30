"""Qwen-Audio-Realtime provider adapter (Alibaba Cloud Model Studio).

M1.1 target: ``qwen-audio-3.1-realtime-flash`` / ``qwen-audio-3.1-realtime-plus``
over the workspace-scoped Beijing or Singapore realtime WebSocket.  The
Microduck side keeps its M1 24 kHz mono transport; this provider resamples the
24 kHz input to the model's documented 16 kHz PCM16 mono input inside the
provider, and consumes the model's 24 kHz PCM16 mono output unchanged.

SDK surface used (verified against dashscope 2.1.6 installed in backend/.venv):
  client = dashscope.Client(api_key=..., workspace=..., region=...)
  session = client.audio.realtime.connect(model=..., workspace=...)
  session.connect(); session.update_session(...)
  session.append_audio(bytes); session.commit(); session.create_response()
  session.events()  # blocking iterator, read in a daemon thread
  session.close(); client.close()

The provider waits for ``session.created``, sends a PTT ``session.update``
(``turn_detection=null``, input 16 kHz PCM, output 24 kHz PCM), and waits for
``session.updated`` before returning from ``start_session``.  Missing API key,
Workspace ID, model or an unsupported region makes ``status()`` report BLOCKED
and ``connect()``/``start_session()`` raise ProviderUnavailable without any
network call.

Official references:
  - https://help.aliyun.com/en/model-studio/audio-realtime-websocket-access
  - https://help.aliyun.com/en/model-studio/qwen-audio-realtime-user-guides
  - https://help.aliyun.com/en/model-studio/fun-audiochat-client-events
  - https://help.aliyun.com/en/model-studio/qwen-audio-realtime-server-events
"""
from __future__ import annotations

import asyncio
import base64
import importlib.metadata
import logging
import threading
from typing import Any

from app.config import Settings
from app.core.robot_skills import SAFE_ROBOT_TOOL_SCHEMAS
from app.models.events import ProviderEvent, ProviderEventType
from app.providers.audio_resampler import (
    DEFAULT_CUTOFF_HZ,
    DEFAULT_TAPS,
    Pcm24kTo16kResampler,
)
from app.providers.base import BaseProvider, ProviderError, ProviderUnavailable

log = logging.getLogger(__name__)

MIN_SDK_VERSION = (2, 1, 6)
QWEN_REGIONS = ("cn-beijing", "ap-southeast-1")
QWEN_WS_TEMPLATES = {
    "cn-beijing": "wss://{workspace}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime",
    "ap-southeast-1": "wss://{workspace}.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/realtime",
}
SUPPORTED_MODELS = (
    "qwen-audio-3.1-realtime-flash",
    "qwen-audio-3.1-realtime-plus",
)
# The model's wire audio formats.  "pcm" means 16-bit, mono at the rates below
# (see the official client events page: input_audio_format / output_audio_format).
INPUT_AUDIO_FORMAT = "pcm"
OUTPUT_AUDIO_FORMAT = "pcm"
INPUT_RATE = 16000
OUTPUT_RATE = 24000
INPUT_CHANNELS = 1
OUTPUT_CHANNELS = 1
SAMPLE_WIDTH_BITS = 16
PLAYBACK_CHUNK_BYTES = 960  # 20 ms of 24 kHz mono S16_LE, matching the M1 device playback frame
HANDSHAKE_TIMEOUT_S = 10.0


def build_ws_url(region: str, workspace: str) -> str:
    """Return the workspace-scoped endpoint (without the model query string)."""
    template = QWEN_WS_TEMPLATES.get(region)
    if template is None:
        raise ValueError(
            f"unsupported Qwen region {region!r}; supported: {', '.join(QWEN_REGIONS)}"
        )
    if not workspace:
        raise ValueError("workspace is required")
    return template.format(workspace=workspace)


def _parse_version(text: str) -> tuple[int, ...]:
    parts: list[int] = []
    for piece in text.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def qwen_sdk_version() -> str | None:
    try:
        return importlib.metadata.version("dashscope")
    except importlib.metadata.PackageNotFoundError:
        return None


class QwenRealtimeProvider(BaseProvider):
    name = "qwen"
    simulated = False

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self._settings = settings
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: Any = None
        self._session: Any = None
        self._receiver_thread: threading.Thread | None = None
        self._connected = False
        self._text_source: str | None = None
        self._text_seen = False
        self._closed = False
        self._resampler = Pcm24kTo16kResampler()
        self._input_dirty = False
        self._output_pending = bytearray()
        self._session_created = threading.Event()
        self._session_updated = threading.Event()
        self._handshake_failed = threading.Event()
        self._handshake_done = False
        self._handshake_error = ""
        # Function Calling state for the response currently being received.
        # Keyed by the output item id so argument deltas can be merged even
        # when the first event only carries call_id or name.
        self._response_tool_calls: dict[str, dict[str, Any]] = {}
        self._response_tool_order: list[str] = []

    # ---------- status ----------
    def blockers(self) -> list[str]:
        s = self._settings
        reasons: list[str] = []
        version = qwen_sdk_version()
        if version is None:
            reasons.append(f"dashscope SDK is not installed (need >= {'.'.join(map(str, MIN_SDK_VERSION))})")
        elif _parse_version(version) < MIN_SDK_VERSION:
            reasons.append(
                f"dashscope SDK {version} is older than {'.'.join(map(str, MIN_SDK_VERSION))}"
            )
        if not s.qwen_api_key:
            reasons.append("DASHSCOPE_API_KEY is not set")
        if not s.qwen_workspace_id:
            reasons.append("QWEN_WORKSPACE_ID is not set")
        if not s.qwen_model:
            reasons.append("QWEN_MODEL is not set")
        elif s.qwen_model not in SUPPORTED_MODELS:
            reasons.append(
                "QWEN_MODEL must be qwen-audio-3.1-realtime-flash or "
                "qwen-audio-3.1-realtime-plus"
            )
        if s.qwen_region not in QWEN_REGIONS:
            reasons.append(
                f"QWEN_REGION {s.qwen_region!r} must be one of {', '.join(QWEN_REGIONS)} "
                "(the official Qwen-Audio-Realtime regions are Beijing and Singapore)"
            )
        return reasons

    def _endpoint_template(self) -> str | None:
        """Official endpoint with a masked workspace (never exposes the real ID)."""
        s = self._settings
        if s.qwen_region not in QWEN_REGIONS:
            return None
        try:
            base = build_ws_url(s.qwen_region, "<workspace>")
        except ValueError:
            return None
        if s.qwen_model:
            return f"{base}?model={s.qwen_model}"
        return base

    def _describe_error(self, exc: BaseException) -> str:
        """Return safe error details for logs/UI without API key or workspace."""
        parts = [type(exc).__name__]
        code = getattr(exc, "code", None)
        status = getattr(exc, "status_code", None)
        if code:
            parts.append(f"code={code}")
        if status:
            parts.append(f"status={status}")
        message = getattr(exc, "message", None)
        if not isinstance(message, str) or not message:
            message = str(exc) or ""
        if message:
            parts.append(" ".join(message.split()))
        detail = " | ".join(parts)
        s = self._settings
        for secret in (s.qwen_api_key, s.qwen_workspace_id):
            if secret:
                detail = detail.replace(secret, "<redacted>")
        return detail[:600]

    def status(self) -> dict:
        reasons = self.blockers()
        return {
            "name": "qwen",
            "available": not reasons,
            "simulated": False,
            "reason": "; ".join(reasons) if reasons else None,
            "details": {
                "protocol": "qwen_audio_realtime",
                "sdk_version": qwen_sdk_version(),
                "min_sdk_version": ".".join(map(str, MIN_SDK_VERSION)),
                "region": self._settings.qwen_region,
                "model": self._settings.qwen_model,
                "workspace_configured": bool(self._settings.qwen_workspace_id),
                "api_key_configured": bool(self._settings.qwen_api_key),
                "endpoint_template": self._endpoint_template(),
                "custom_ws_url_configured": bool(self._settings.qwen_ws_url),
                "turn_detection": None,
                "input": {
                    "direction": "microphone -> Qwen",
                    "format": INPUT_AUDIO_FORMAT,
                    "sample_rate": INPUT_RATE,
                    "channels": INPUT_CHANNELS,
                    "bit_depth": SAMPLE_WIDTH_BITS,
                    "source_sample_rate": 24000,
                    "resampler": {
                        "type": "polyphase_windowed_sinc_fir",
                        "ratio": "3/2",
                        "taps": DEFAULT_TAPS,
                        "cutoff_hz": DEFAULT_CUTOFF_HZ,
                    },
                },
                "output": {
                    "direction": "Qwen -> Microduck speaker",
                    "format": OUTPUT_AUDIO_FORMAT,
                    "sample_rate": OUTPUT_RATE,
                    "channels": OUTPUT_CHANNELS,
                    "bit_depth": SAMPLE_WIDTH_BITS,
                },
                "real_session_tested": False,
            },
        }

    # ---------- lifecycle ----------
    async def connect(self) -> None:
        reasons = self.blockers()
        if reasons:
            raise ProviderUnavailable("Qwen Realtime BLOCKED: " + "; ".join(reasons))
        try:
            import dashscope  # noqa: F401
        except Exception as exc:  # pragma: no cover
            raise ProviderUnavailable(f"Qwen Realtime BLOCKED: dashscope import failed: {type(exc).__name__}") from exc
        self._loop = asyncio.get_running_loop()
        s = self._settings
        self._client = await asyncio.to_thread(
            dashscope.Client,
            api_key=s.qwen_api_key,
            workspace=s.qwen_workspace_id,
            region=s.qwen_region,
        )
        self._connected = True

    def _session_update_options(self) -> dict[str, Any]:
        s = self._settings
        options: dict[str, Any] = {
            "output_modalities": ["text", "audio"],
            "enable_turn_detection": False,
            "enable_input_audio_transcription": True,
            "input_audio_format": INPUT_AUDIO_FORMAT,
            "output_audio_format": OUTPUT_AUDIO_FORMAT,
            "tools": SAFE_ROBOT_TOOL_SCHEMAS,
        }
        if s.qwen_voice:
            options["voice"] = s.qwen_voice
        if s.qwen_instructions:
            options["instructions"] = s.qwen_instructions
        return options

    async def _wait_handshake_event(self, event: threading.Event, name: str) -> None:
        arrived = await asyncio.to_thread(event.wait, HANDSHAKE_TIMEOUT_S)
        if not arrived:
            raise ProviderError(
                f"Qwen Realtime handshake failed: {name} not received within "
                f"{HANDSHAKE_TIMEOUT_S:.0f}s"
            )
        if self._handshake_failed.is_set():
            raise ProviderError(self._handshake_error or "Qwen Realtime handshake failed")

    async def start_session(self, session_id: str) -> None:
        if not self._connected:
            await self.connect()
        s = self._settings
        self._session_id = session_id
        self._resampler.reset()
        self._input_dirty = False
        self._output_pending.clear()
        self._text_source = None
        self._text_seen = False
        self._session_created.clear()
        self._session_updated.clear()
        self._handshake_failed.clear()
        self._handshake_done = False
        self._handshake_error = ""
        self._reset_tool_calls()

        kwargs: dict[str, Any] = {
            "model": s.qwen_model,
            "workspace": s.qwen_workspace_id,
        }
        if s.qwen_ws_url:
            kwargs["ws_url"] = s.qwen_ws_url
        session = self._client.audio.realtime.connect(**kwargs)
        self._session = session
        await asyncio.to_thread(session.connect)
        self._receiver_thread = threading.Thread(
            target=self._receiver_loop,
            args=(session,),
            name="qwen-realtime-receiver",
            daemon=True,
        )
        self._receiver_thread.start()
        # Official sequence: session.created -> session.update -> session.updated.
        await self._wait_handshake_event(self._session_created, "session.created")
        try:
            await asyncio.to_thread(session.update_session, **self._session_update_options())
        except Exception as exc:
            raise ProviderError(
                f"Qwen Realtime session.update failed: {type(exc).__name__}"
            ) from exc
        await self._wait_handshake_event(self._session_updated, "session.updated")
        log.info(
            "Qwen Realtime session ready: model=%s region=%s ptt=true input=%s/%dHz/%dch output=%s/%dHz/%dch",
            s.qwen_model,
            s.qwen_region,
            INPUT_AUDIO_FORMAT,
            INPUT_RATE,
            INPUT_CHANNELS,
            OUTPUT_AUDIO_FORMAT,
            OUTPUT_RATE,
            OUTPUT_CHANNELS,
        )

    async def send_audio(self, pcm: bytes, sequence_number: int) -> None:
        if self._session is None:
            raise RuntimeError("Qwen Realtime session is not open")
        if sequence_number == 0:
            # A new PTT utterance starts at seq 0.  If the previous utterance
            # was aborted before finish_input(), discard its uncommitted remote
            # buffer and reset local resampler state so turns cannot bleed into
            # each other.
            if self._input_dirty:
                await asyncio.to_thread(self._session.clear_appended_audio)
            self._resampler.reset()
            self._input_dirty = False
        pcm16 = self._resampler.feed(pcm)
        if not pcm16:
            return
        await asyncio.to_thread(self._session.append_audio, pcm16)
        self._input_dirty = True

    async def finish_input(self) -> None:
        if self._session is None:
            raise RuntimeError("Qwen Realtime session is not open")
        await asyncio.to_thread(self._session.commit)
        await asyncio.to_thread(self._session.create_response)
        self._resampler.reset()
        self._input_dirty = False

    async def send_tool_results(self, outputs: list[dict[str, str]]) -> None:
        """Write function-call results back and start the follow-up response."""
        if self._session is None:
            raise ProviderError("Qwen Realtime session is not open")
        if not outputs:
            raise ProviderError("no function-call outputs to send")
        clean: list[tuple[str, str]] = []
        for output in outputs:
            call_id = output.get("call_id") if isinstance(output, dict) else None
            if not isinstance(call_id, str) or not call_id:
                raise ProviderError("function-call output is missing call_id")
            clean.append((call_id, str(output.get("output") or "")))

        def send() -> None:
            for call_id, text in clean:
                # Qwen-Audio-Realtime client event reference: the second round
                # of inference requires a function_call_output conversation
                # item followed by response.create.
                self._session.create_item(
                    {"type": "function_call_output", "call_id": call_id, "output": text}
                )
            self._session.create_response()

        try:
            await asyncio.to_thread(send)
        except Exception as exc:
            raise ProviderError(
                f"Qwen tool-result callback failed: {type(exc).__name__}"
            ) from exc

    async def close(self) -> None:
        session, client = self._session, self._client
        self._session = None
        self._connected = False
        self._input_dirty = False
        self._output_pending.clear()
        self._reset_tool_calls()
        self._resampler.reset()
        try:
            if session is not None:
                await asyncio.to_thread(session.close)
        except Exception:
            log.debug("error closing Qwen session", exc_info=True)
        try:
            if client is not None:
                close = getattr(client, "close", None)
                if close is not None:
                    await asyncio.to_thread(close)
        except Exception:
            log.debug("error closing Qwen client", exc_info=True)
        self._finish_events()

    # ---------- receiver thread ----------
    def _receiver_loop(self, session: Any) -> None:
        try:
            for event in session.events():
                if isinstance(event, dict):
                    kind = event.get("type")
                    if kind == "session.created":
                        self._session_created.set()
                        log.info("Qwen Realtime event: session.created")
                    elif kind == "session.updated":
                        self._handshake_done = True
                        self._session_updated.set()
                        log.info("Qwen Realtime event: session.updated")
                    elif kind == "error" and not self._handshake_done:
                        err = event.get("error") if isinstance(event.get("error"), dict) else {}
                        code = err.get("code") or "error"
                        message = err.get("message") or "Qwen Realtime error"
                        self._handshake_error = f"Qwen Realtime error during handshake: {code}: {message}"
                        self._handshake_failed.set()
                        self._session_created.set()
                        self._session_updated.set()
                for mapped in self._map_event(event):
                    self._emit_threadsafe(mapped)
                if isinstance(event, dict) and event.get("type") in ("session.finished", "session.closed"):
                    break
        except Exception as exc:
            if not self._closed:
                detail = self._describe_error(exc)
                log.warning("Qwen receiver ended: %s", detail)
                message = f"Qwen Realtime connection error: {detail}"
                if not self._handshake_done:
                    self._handshake_error = message
                    self._handshake_failed.set()
                    self._session_created.set()
                    self._session_updated.set()
                self._emit_threadsafe(
                    ProviderEvent(
                        type=ProviderEventType.PROVIDER_ERROR,
                        session_id=self._session_id,
                        text=message,
                        simulated=False,
                        metadata={"provider": "qwen"},
                    )
                )
        finally:
            if not self._handshake_done:
                self._handshake_error = self._handshake_error or "Qwen receiver stopped before handshake"
                self._handshake_failed.set()
                self._session_created.set()
                self._session_updated.set()
            self._end_events_threadsafe()

    def _end_events_threadsafe(self) -> None:
        if self._closed:
            return
        self._closed = True
        loop = self._loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(self._events.put_nowait, None)

    # ---------- Function Calling assembly ----------
    def _reset_tool_calls(self) -> None:
        self._response_tool_calls = {}
        self._response_tool_order = []

    def _tool_entry(self, item_id: str | None, call_id: str | None) -> dict[str, Any] | None:
        """Find the entry for an event that may carry only one of the ids."""
        if item_id and item_id in self._response_tool_calls:
            return self._response_tool_calls[item_id]
        if call_id:
            for entry in self._response_tool_calls.values():
                if entry.get("call_id") == call_id:
                    return entry
        return None

    def _remember_tool_item(self, item: Any) -> None:
        if not isinstance(item, dict) or item.get("type") != "function_call":
            return
        call_id = item.get("call_id") if isinstance(item.get("call_id"), str) else None
        item_id = item.get("id") if isinstance(item.get("id"), str) else None
        key = item_id or call_id
        if not key:
            return
        entry = self._response_tool_calls.get(key)
        if entry is None:
            entry = {"call_id": call_id, "name": None, "arguments": "", "complete": False}
            self._response_tool_calls[key] = entry
            self._response_tool_order.append(key)
        if call_id:
            entry["call_id"] = call_id
        name = item.get("name")
        if isinstance(name, str) and name:
            entry["name"] = name
        arguments = item.get("arguments")
        if isinstance(arguments, str) and arguments:
            entry["arguments"] = arguments
            entry["complete"] = True

    def _record_tool_argument_delta(self, event: dict) -> None:
        item_id = event.get("item_id") if isinstance(event.get("item_id"), str) else None
        call_id = event.get("call_id") if isinstance(event.get("call_id"), str) else None
        entry = self._tool_entry(item_id, call_id)
        if entry is None:
            key = item_id or call_id
            if not key:
                return
            entry = {"call_id": call_id, "name": None, "arguments": "", "complete": False}
            self._response_tool_calls[key] = entry
            self._response_tool_order.append(key)
        if call_id and not entry.get("call_id"):
            entry["call_id"] = call_id
        delta = event.get("delta")
        if isinstance(delta, str) and delta:
            entry["arguments"] = str(entry.get("arguments") or "") + delta

    def _record_tool_arguments_done(self, event: dict) -> None:
        item_id = event.get("item_id") if isinstance(event.get("item_id"), str) else None
        call_id = event.get("call_id") if isinstance(event.get("call_id"), str) else None
        entry = self._tool_entry(item_id, call_id)
        if entry is None:
            key = item_id or call_id
            if not key:
                return
            entry = {"call_id": call_id, "name": None, "arguments": "", "complete": False}
            self._response_tool_calls[key] = entry
            self._response_tool_order.append(key)
        if call_id:
            entry["call_id"] = call_id
        name = event.get("name")
        if isinstance(name, str) and name:
            entry["name"] = name
        arguments = event.get("arguments")
        if isinstance(arguments, str):
            entry["arguments"] = arguments
        entry["complete"] = True

    def _merge_tool_calls_from_response(self, response: dict) -> None:
        output = response.get("output")
        if not isinstance(output, list):
            return
        for item in output:
            self._remember_tool_item(item)

    def _collected_tool_calls(self) -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []
        for key in self._response_tool_order:
            entry = self._response_tool_calls.get(key)
            if not isinstance(entry, dict):
                continue
            call_id = entry.get("call_id")
            if not isinstance(call_id, str) or not call_id:
                continue
            name = entry.get("name")
            arguments = entry.get("arguments")
            calls.append(
                {
                    "call_id": call_id,
                    "name": name if isinstance(name, str) else "",
                    "arguments": arguments if isinstance(arguments, str) else "",
                }
            )
        return calls

    def _text_delta(self, source: str, text: str, event: dict) -> ProviderEvent | None:
        if not text:
            return None
        if self._text_source is None:
            self._text_source = source
        if source != self._text_source:
            return None  # avoid duplicate text from audio_transcript vs text streams
        self._text_seen = True
        return ProviderEvent(
            type=ProviderEventType.RESPONSE_TEXT_DELTA,
            session_id=self._session_id,
            text=text,
            simulated=False,
            metadata={
                "provider": "qwen",
                "model": self._settings.qwen_model,
                "source": source,
                "response_id": event.get("response_id"),
            },
        )

    def _map_event(self, event: dict) -> list[ProviderEvent]:
        if not isinstance(event, dict):
            return []
        kind = str(event.get("type", ""))
        meta = {"provider": "qwen", "model": self._settings.qwen_model, "simulated": False}
        out: list[ProviderEvent] = []
        if kind == "conversation.item.input_audio_transcription.delta":
            text = event.get("transcript") or event.get("text") or ""
            if text:
                out.append(ProviderEvent(type=ProviderEventType.TRANSCRIPT_PARTIAL, session_id=self._session_id,
                                         text=text, simulated=False, metadata=meta))
        elif kind == "conversation.item.input_audio_transcription.completed":
            text = event.get("transcript") or event.get("text") or ""
            out.append(ProviderEvent(type=ProviderEventType.TRANSCRIPT_FINAL, session_id=self._session_id,
                                     text=text, simulated=False, metadata=meta))
        elif kind == "conversation.item.input_audio_transcription.failed":
            err = event.get("error") if isinstance(event.get("error"), dict) else {}
            out.append(ProviderEvent(type=ProviderEventType.PROVIDER_ERROR, session_id=self._session_id,
                                     text=f"Qwen input transcription failed: {err.get('message') or 'unknown error'}",
                                     simulated=False, metadata={**meta, "code": err.get("code")}))
        elif kind == "response.created":
            self._text_source = None
            self._text_seen = False
            self._output_pending.clear()
            self._reset_tool_calls()
        elif kind in ("response.output_item.added", "response.output_item.done"):
            self._remember_tool_item(event.get("item"))
        elif kind == "response.function_call_arguments.delta":
            self._record_tool_argument_delta(event)
        elif kind == "response.function_call_arguments.done":
            self._record_tool_arguments_done(event)
        elif kind == "response.audio_transcript.delta":
            ev = self._text_delta("audio_transcript", event.get("delta") or "", event)
            if ev:
                out.append(ev)
        elif kind == "response.text.delta":
            ev = self._text_delta("text", event.get("delta") or "", event)
            if ev:
                out.append(ev)
        elif kind in ("response.audio_transcript.done", "response.text.done"):
            source = "audio_transcript" if kind.startswith("response.audio_transcript") else "text"
            text = event.get("transcript") or event.get("text") or ""
            if text and not self._text_seen and (self._text_source is None or self._text_source == source):
                self._text_source = source
                self._text_seen = True
                out.append(ProviderEvent(type=ProviderEventType.RESPONSE_TEXT_DELTA, session_id=self._session_id,
                                         text=text, simulated=False,
                                         metadata={**meta, "source": source, "response_id": event.get("response_id")}))
        elif kind == "response.audio.delta":
            delta = event.get("delta")
            if isinstance(delta, str) and delta:
                try:
                    pcm = base64.b64decode(delta)
                except Exception:
                    pcm = b""
                if pcm:
                    # Qwen-Audio's response.audio.delta chunks are much larger than
                    # the M1 device's 20 ms playback frames (max 4096 bytes in
                    # AudioRouter). Re-chunk to exactly 960-byte frames and keep
                    # the tail until response.done so no audio is lost.
                    self._output_pending.extend(pcm)
                    while len(self._output_pending) >= PLAYBACK_CHUNK_BYTES:
                        chunk = bytes(self._output_pending[:PLAYBACK_CHUNK_BYTES])
                        del self._output_pending[:PLAYBACK_CHUNK_BYTES]
                        out.append(ProviderEvent(type=ProviderEventType.RESPONSE_AUDIO_CHUNK,
                                                 session_id=self._session_id,
                                                 audio=chunk, simulated=False,
                                                 metadata={**meta, "sample_rate": OUTPUT_RATE,
                                                           "format": "pcm16",
                                                           "channels": OUTPUT_CHANNELS,
                                                           "response_id": event.get("response_id")}))
        elif kind == "response.done":
            self._text_source = None
            self._text_seen = False
            response = event.get("response") if isinstance(event.get("response"), dict) else {}
            self._merge_tool_calls_from_response(response)
            status = response.get("status") or "completed"
            if status != "completed":
                self._output_pending.clear()
                details = response.get("status_details") if isinstance(response.get("status_details"), dict) else {}
                err = details.get("error") if isinstance(details.get("error"), dict) else {}
                message = err.get("message") or details.get("reason") or status
                out.append(ProviderEvent(type=ProviderEventType.PROVIDER_ERROR, session_id=self._session_id,
                                         text=f"Qwen Realtime response {status}: {message}",
                                         simulated=False,
                                         metadata={**meta, "response_id": response.get("id") or event.get("response_id"),
                                                   "status": status, "code": err.get("code")}))
            else:
                tool_calls = self._collected_tool_calls()
                expected_calls = len(self._response_tool_order)
                if expected_calls and len(tool_calls) != expected_calls:
                    self._output_pending.clear()
                    out.append(ProviderEvent(
                        type=ProviderEventType.PROVIDER_ERROR,
                        session_id=self._session_id,
                        text="Qwen Realtime function call was missing a call_id",
                        simulated=False,
                        metadata={**meta, "response_id": response.get("id") or event.get("response_id")},
                    ))
                    return out
                if self._output_pending:
                    tail = bytes(self._output_pending)
                    self._output_pending.clear()
                    out.append(ProviderEvent(type=ProviderEventType.RESPONSE_AUDIO_CHUNK,
                                             session_id=self._session_id, audio=tail,
                                             simulated=False,
                                             metadata={**meta, "sample_rate": OUTPUT_RATE,
                                                       "format": "pcm16",
                                                       "channels": OUTPUT_CHANNELS,
                                                       "response_id": response.get("id") or event.get("response_id")}))
                if tool_calls:
                    out.append(ProviderEvent(
                        type=ProviderEventType.TOOL_CALLS,
                        session_id=self._session_id,
                        simulated=False,
                        metadata={**meta,
                                  "response_id": response.get("id") or event.get("response_id"),
                                  "tool_calls": tool_calls},
                    ))
                else:
                    out.append(ProviderEvent(type=ProviderEventType.RESPONSE_COMPLETED, session_id=self._session_id,
                                             simulated=False,
                                             metadata={**meta,
                                                       "response_id": response.get("id") or event.get("response_id"),
                                                       "status": status, "usage": response.get("usage"),
                                                       "input_audio_format": INPUT_AUDIO_FORMAT,
                                                       "input_sample_rate": INPUT_RATE,
                                                       "input_channels": INPUT_CHANNELS,
                                                       "input_bit_depth": SAMPLE_WIDTH_BITS,
                                                       "output_audio_format": OUTPUT_AUDIO_FORMAT,
                                                       "output_sample_rate": OUTPUT_RATE,
                                                       "output_channels": OUTPUT_CHANNELS,
                                                       "output_bit_depth": SAMPLE_WIDTH_BITS}))
        elif kind == "error":
            err = event.get("error") if isinstance(event.get("error"), dict) else {}
            message = err.get("message") or event.get("message") or "Qwen Realtime error"
            code = err.get("code") or event.get("code")
            out.append(ProviderEvent(type=ProviderEventType.PROVIDER_ERROR, session_id=self._session_id,
                                     text=f"Qwen Realtime error: {message}", simulated=False,
                                     metadata={**meta, "code": code}))
        # session.created / session.updated / input_audio_buffer.* / others are ignored here
        return out
