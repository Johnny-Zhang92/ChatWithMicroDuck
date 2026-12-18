"""Minimal RFC 6455 WebSocket client (standard library only, ws:// and wss://).

Used by the Microduck Audio Bridge so the device needs no third-party packages.
Only the client role is implemented (masked frames, text/binary, ping/pong/close).
"""
from __future__ import annotations

import base64
import hashlib
import os
import select
import socket
import ssl
import struct
import threading
import time
from urllib.parse import urlparse

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MESSAGE_BYTES = 2 * 1024 * 1024


class WebSocketError(Exception):
    pass


class WebSocketClosed(WebSocketError):
    pass


class WebSocketClient:
    def __init__(self, url: str, headers: dict[str, str] | None = None,
                 connect_timeout: float = 5.0) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in ("ws", "wss"):
            raise ValueError("URL must start with ws:// or wss://")
        if not parsed.hostname:
            raise ValueError("URL has no host")
        self.url = url
        self.host = parsed.hostname
        self.port = parsed.port or (443 if parsed.scheme == "wss" else 80)
        self.path = parsed.path or "/"
        if parsed.query:
            self.path += "?" + parsed.query
        self.tls = parsed.scheme == "wss"
        self.headers = dict(headers or {})
        self.connect_timeout = connect_timeout
        self._sock: socket.socket | None = None
        self._inbuf = bytearray()
        self._send_lock = threading.Lock()
        self._frag_opcode: int | None = None
        self._frag_data = bytearray()
        self._closed = False

    # ---------------- connection ----------------
    def connect(self) -> None:
        raw = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
        if self.tls:
            ctx = ssl.create_default_context()
            raw = ctx.wrap_socket(raw, server_hostname=self.host)
        self._sock = raw
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        headers = {
            "Host": f"{self.host}:{self.port}",
            "Upgrade": "websocket",
            "Connection": "Upgrade",
            "Sec-WebSocket-Key": key,
            "Sec-WebSocket-Version": "13",
            "User-Agent": "Microduck-AudioBridge/0.1",
        }
        headers.update(self.headers)
        lines = [f"GET {self.path} HTTP/1.1"] + [f"{k}: {v}" for k, v in headers.items()]
        request = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8")
        self._sock.sendall(request)
        self._sock.settimeout(self.connect_timeout)
        buf = bytearray()
        while b"\r\n\r\n" not in buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                self.close()
                raise WebSocketError("connection closed during handshake")
            buf.extend(chunk)
            if len(buf) > 65536:
                self.close()
                raise WebSocketError("handshake response too large")
        head, _, rest = bytes(buf).partition(b"\r\n\r\n")
        text = head.decode("latin1")
        lines = text.split("\r\n")
        status = lines[0].split(" ", 2)
        if len(status) < 2 or status[1] != "101":
            self.close()
            raise WebSocketError(f"websocket upgrade rejected: {lines[0][:120]}")
        hdrs: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                hdrs[k.strip().lower()] = v.strip()
        expect = base64.b64encode(hashlib.sha1((key + GUID).encode("ascii")).digest()).decode("ascii")
        if hdrs.get("sec-websocket-accept") != expect:
            self.close()
            raise WebSocketError("invalid Sec-WebSocket-Accept")
        self._inbuf = bytearray(rest)
        self._sock.settimeout(1.0)
        self._closed = False

    def close(self) -> None:
        sock = self._sock
        self._sock = None
        self._closed = True
        if sock is not None:
            try:
                self._send_frame(sock, 0x8, b"")
            except Exception:
                pass
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                sock.close()
            except Exception:
                pass

    @property
    def connected(self) -> bool:
        return self._sock is not None and not self._closed

    # ---------------- sending ----------------
    @staticmethod
    def _mask(payload: bytes) -> bytes:
        mask = os.urandom(4)
        if not payload:
            return mask
        # small frames: a simple XOR comprehension is fast enough
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        return mask + masked

    def _send_frame(self, sock, opcode: int, payload: bytes) -> None:
        header = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack("!H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack("!Q", n)
        header += self._mask(payload)
        sock.sendall(bytes(header))

    def send_text(self, text: str) -> None:
        self._send(0x1, text.encode("utf-8"))

    def send_binary(self, data: bytes) -> None:
        self._send(0x2, data)

    def _send(self, opcode: int, payload: bytes) -> None:
        sock = self._sock
        if sock is None or self._closed:
            raise WebSocketClosed("websocket is closed")
        with self._send_lock:
            try:
                self._send_frame(sock, opcode, payload)
            except OSError as exc:
                self._closed = True
                raise WebSocketClosed(f"send failed: {type(exc).__name__}") from exc

    # ---------------- receiving ----------------
    def _parse_frame(self):
        buf = self._inbuf
        if len(buf) < 2:
            return None
        b1, b2 = buf[0], buf[1]
        fin = bool(b1 & 0x80)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        pos = 2
        if length == 126:
            if len(buf) < 4:
                return None
            length = struct.unpack_from("!H", buf, 2)[0]
            pos = 4
        elif length == 127:
            if len(buf) < 10:
                return None
            length = struct.unpack_from("!Q", buf, 2)[0]
            pos = 10
        if length > MAX_MESSAGE_BYTES:
            raise WebSocketError("incoming frame too large")
        mask_key = None
        if masked:
            if len(buf) < pos + 4:
                return None
            mask_key = bytes(buf[pos:pos + 4])
            pos += 4
        if len(buf) < pos + length:
            return None
        payload = bytes(buf[pos:pos + length])
        del buf[:pos + length]
        if mask_key:
            payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
        return fin, opcode, payload

    def _handle_frame(self, fin: bool, opcode: int, payload: bytes):
        if opcode == 0x9:  # ping
            self._send(0xA, payload)
            return None
        if opcode == 0xA:  # pong
            return None
        if opcode == 0x8:  # close
            try:
                self._send(0x8, payload[:2])
            except Exception:
                pass
            self._closed = True
            raise WebSocketClosed("server closed the connection")
        if opcode in (0x1, 0x2):
            if self._frag_opcode is not None:
                raise WebSocketError("unexpected new data frame during fragmentation")
            if fin:
                return self._message(opcode, payload)
            self._frag_opcode = opcode
            self._frag_data = bytearray(payload)
            return None
        if opcode == 0x0:  # continuation
            if self._frag_opcode is None:
                raise WebSocketError("unexpected continuation frame")
            self._frag_data.extend(payload)
            if len(self._frag_data) > MAX_MESSAGE_BYTES:
                raise WebSocketError("incoming message too large")
            if fin:
                opcode = self._frag_opcode
                data = bytes(self._frag_data)
                self._frag_opcode = None
                self._frag_data = bytearray()
                return self._message(opcode, data)
            return None
        raise WebSocketError(f"unsupported opcode {opcode}")

    @staticmethod
    def _message(opcode: int, payload: bytes):
        if opcode == 0x1:
            return "text", payload.decode("utf-8", "replace")
        return "binary", payload

    def recv(self, timeout: float = 1.0):
        """Return ('text', str) / ('binary', bytes), or None on timeout/close."""
        sock = self._sock
        if sock is None or self._closed:
            return None
        deadline = time.monotonic() + timeout
        while True:
            try:
                frame = self._parse_frame()
            except WebSocketError:
                raise
            if frame is not None:
                msg = self._handle_frame(*frame)
                if msg is not None:
                    return msg
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                readable, _, _ = select.select([sock], [], [], remaining)
            except (ValueError, OSError):
                return None
            if not readable:
                return None
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return None
            if not chunk:
                self._closed = True
                return None
            self._inbuf.extend(chunk)
