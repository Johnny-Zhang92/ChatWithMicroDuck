"""M0-E TCP echo client (runs on Microduck, connects to laptop).
Measures per-message RTT over one persistent TCP connection and verifies
echoed payload integrity. Output is JSON on stdout.
Usage: python3 tcp_echo_client.py host port [count] [payload_bytes]
"""
import json
import os
import socket
import statistics
import struct
import sys
import time

HOST = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.110"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 18080
COUNT = int(sys.argv[3]) if len(sys.argv) > 3 else 1000
PAYLOAD = int(sys.argv[4]) if len(sys.argv) > 4 else 64

def recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("peer closed")
        buf.extend(chunk)
    return bytes(buf)

def main():
    result = {"host": HOST, "port": PORT, "count": COUNT, "payload": PAYLOAD}
    t_conn0 = time.perf_counter()
    s = socket.create_connection((HOST, PORT), timeout=5)
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    s.settimeout(5)
    result["connect_ms"] = round((time.perf_counter() - t_conn0) * 1000, 3)
    local = s.getsockname(); peer = s.getpeername()
    result["local"] = f"{local[0]}:{local[1]}"; result["peer"] = f"{peer[0]}:{peer[1]}"

    # warm-up 5 messages
    for i in range(5):
        payload = struct.pack("!II", i, 0x5A5A5A5A) + b"warm" * ((PAYLOAD - 12) // 4)
        payload = payload[:PAYLOAD].ljust(PAYLOAD, b"\0")
        s.sendall(payload)
        if recv_exact(s, len(payload)) != payload:
            raise RuntimeError("warmup mismatch")

    rtts = []
    errors = 0
    mismatches = 0
    max_payload = PAYLOAD
    for i in range(COUNT):
        payload = struct.pack("!II", i, (i * 2654435761) & 0xFFFFFFFF) + os.urandom(max(0, PAYLOAD - 8))
        payload = payload[:PAYLOAD]
        t0 = time.perf_counter()
        try:
            s.sendall(payload)
            echoed = recv_exact(s, len(payload))
        except Exception as e:
            errors += 1
            result["first_error"] = repr(e)
            break
        rtts.append((time.perf_counter() - t0) * 1000)
        if echoed != payload:
            mismatches += 1
    try:
        s.shutdown(socket.SHUT_WR)
    except OSError:
        pass
    s.close()

    rtts_sorted = sorted(rtts)
    def pct(p):
        if not rtts_sorted:
            return None
        k = min(len(rtts_sorted) - 1, int(round((len(rtts_sorted) - 1) * p)))
        return rtts_sorted[k]
    result.update({
        "sent": len(rtts), "errors": errors, "mismatches": mismatches,
        "loss": COUNT - len(rtts),
        "rtt_ms": {
            "mean": round(statistics.mean(rtts), 3) if rtts else None,
            "min": round(min(rtts), 3) if rtts else None,
            "max": round(max(rtts), 3) if rtts else None,
            "p50": round(pct(0.50), 3) if rtts else None,
            "p95": round(pct(0.95), 3) if rtts else None,
            "p99": round(pct(0.99), 3) if rtts else None,
            "stdev": round(statistics.pstdev(rtts), 3) if rtts else None,
        },
    })
    # throughput-ish phase: COUNT/5 messages of 4 KiB each on same connection check (new connection)
    s2 = socket.create_connection((HOST, PORT), timeout=5)
    s2.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    s2.settimeout(5)
    big = os.urandom(4096)
    t0 = time.perf_counter()
    nbig = 200
    okbig = 0
    for _ in range(nbig):
        s2.sendall(big)
        if recv_exact(s2, len(big)) == big:
            okbig += 1
    dt = time.perf_counter() - t0
    result["bulk_4k"] = {"messages": nbig, "ok": okbig, "seconds": round(dt, 3),
                         "one_way_MiBps_approx": round(nbig * 4096 / dt / 1e6 / 2, 3)}
    s2.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
