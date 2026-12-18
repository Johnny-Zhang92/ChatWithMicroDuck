"""Minimal RFC6455 WebSocket echo client (stdlib only) for Microduck side.
Sends JSON text frames and binary frames, verifies sequence + payload integrity,
records RTTs. Output JSON on stdout.
Usage: python3 ws_echo_client_stdlib.py host port [text_count] [bin_count] [bin_bytes]
"""
import base64
import hashlib
import json
import os
import socket
import statistics
import struct
import sys
import time

HOST = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.110"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 18081
N_TEXT = int(sys.argv[3]) if len(sys.argv) > 3 else 300
N_BIN = int(sys.argv[4]) if len(sys.argv) > 4 else 300
BIN_BYTES = int(sys.argv[5]) if len(sys.argv) > 5 else 4096
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class WS:
    def __init__(self, host, port, path="/"):
        self.s = socket.create_connection((host, port), timeout=5)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.s.settimeout(10)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.s.sendall(req.encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = self.s.recv(4096)
            if not chunk:
                raise ConnectionError("handshake closed")
            resp += chunk
        head, _, rest = resp.partition(b"\r\n\r\n")
        lines = head.decode("latin1").split("\r\n")
        if " 101 " not in lines[0]:
            raise RuntimeError("handshake failed: " + lines[0])
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        expect = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        if headers.get("sec-websocket-accept") != expect:
            raise RuntimeError("bad Sec-WebSocket-Accept")
        self.buf = bytearray(rest)
        self.headers = headers

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(max(4096, n - len(self.buf)))
            if not chunk:
                raise ConnectionError("closed")
            self.buf.extend(chunk)
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def send_frame(self, opcode, payload=b""):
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
        mask = os.urandom(4)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.s.sendall(bytes(header) + masked)

    def recv_frame(self):
        while True:
            b1, b2 = self._read(2)
            fin = b1 & 0x80
            opcode = b1 & 0x0F
            masked = b2 & 0x80
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._read(8))[0]
            mask = self._read(4) if masked else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 0x9:  # ping
                self.send_frame(0xA, data)
                continue
            if opcode == 0xA:  # pong
                continue
            if opcode == 0x8:  # close
                raise ConnectionError("server close frame")
            return opcode, data, bool(fin)

    def send_text(self, text):
        self.send_frame(0x1, text.encode())

    def send_binary(self, data):
        self.send_frame(0x2, data)

    def close(self):
        try:
            self.send_frame(0x8, b"")
        except Exception:
            pass
        self.s.close()


def pct(sorted_vals, p):
    if not sorted_vals:
        return None
    k = min(len(sorted_vals) - 1, int(round((len(sorted_vals) - 1) * p)))
    return round(sorted_vals[k], 3)


def summarize(vals):
    sv = sorted(vals)
    return {"n": len(vals), "mean": round(statistics.mean(vals), 3),
            "min": round(min(vals), 3), "max": round(max(vals), 3),
            "p50": pct(sv, 0.5), "p95": pct(sv, 0.95), "p99": pct(sv, 0.99),
            "stdev": round(statistics.pstdev(vals), 3)}


def main():
    res = {"host": HOST, "port": PORT, "text_count": N_TEXT, "bin_count": N_BIN, "bin_bytes": BIN_BYTES}
    t0 = time.perf_counter()
    ws = WS(HOST, PORT, "/m0")
    res["handshake_ms"] = round((time.perf_counter() - t0) * 1000, 3)
    res["upgrade_headers"] = {k: v for k, v in ws.headers.items() if k in ("upgrade", "connection", "server", "sec-websocket-extensions")}

    text_rtts, bin_rtts = [], []
    text_ok = bin_ok = 0
    first_err = None
    try:
        for i in range(N_TEXT):
            msg = {"seq": i, "kind": "m0-text", "payload": os.urandom(32).hex()}
            raw = json.dumps(msg, separators=(",", ":"))
            t0 = time.perf_counter()
            ws.send_text(raw)
            op, data, fin = ws.recv_frame()
            dt = (time.perf_counter() - t0) * 1000
            if op != 0x1:
                raise RuntimeError(f"unexpected opcode {op}")
            got = json.loads(data.decode())
            if got.get("seq") != i or got.get("payload") != msg["payload"]:
                raise RuntimeError("text echo mismatch")
            text_rtts.append(dt); text_ok += 1
        for i in range(N_BIN):
            seq = struct.pack("!I", i)
            body = seq + os.urandom(BIN_BYTES - 4)
            t0 = time.perf_counter()
            ws.send_binary(body)
            op, data, fin = ws.recv_frame()
            dt = (time.perf_counter() - t0) * 1000
            if op != 0x2:
                raise RuntimeError(f"unexpected opcode {op}")
            if data != body or struct.unpack("!I", data[:4])[0] != i:
                raise RuntimeError(f"binary mismatch at seq {i}")
            bin_rtts.append(dt); bin_ok += 1
    except Exception as e:
        first_err = repr(e)
    finally:
        ws.close()
    res.update({
        "text_ok": text_ok, "text_loss": N_TEXT - text_ok,
        "text_rtt_ms": summarize(text_rtts) if text_rtts else None,
        "bin_ok": bin_ok, "bin_loss": N_BIN - bin_ok,
        "bin_rtt_ms": summarize(bin_rtts) if bin_rtts else None,
        "first_error": first_err,
    })
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
