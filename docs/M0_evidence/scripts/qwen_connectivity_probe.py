"""M0-F pre-auth connectivity probe (no API key used, nothing secret printed).

For each documented / exploratory WebSocket endpoint it performs:
  1. DNS resolution
  2. TCP connect (direct, or CONNECT tunnel through the configured local HTTP proxy)
  3. TLS handshake (certificate verified)
  4. HTTP/1.1 WebSocket upgrade request WITHOUT Authorization
  5. records status line / headers / short body, then closes.

Usage: python qwen_connectivity_probe.py direct|proxy [proxy_url]
Output: JSON on stdout.
"""
import base64
import json
import os
import socket
import ssl
import sys
import time

MODE = sys.argv[1] if len(sys.argv) > 1 else "direct"
PROXY = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:15556"

TARGETS = [
    # documented legacy domains + documented legacy realtime model (docs: old models may keep using original domains)
    {"label": "singapore-legacy-domain", "host": "dashscope-intl.aliyuncs.com", "port": 443,
     "path": "/api-ws/v1/realtime?model=qwen3-omni-flash-realtime-2025-09-15",
     "basis": "official WebSocket access doc: legacy domain for old models"},
    {"label": "beijing-legacy-domain", "host": "dashscope.aliyuncs.com", "port": 443,
     "path": "/api-ws/v1/realtime?model=qwen3-omni-flash-realtime-2025-09-15",
     "basis": "official WebSocket access doc: legacy domain for old models"},
    # US (Virginia) DashScope domain from the official region page; the realtime path/model pairing is
    # exploratory (the current realtime WS doc uses workspace-specific US domains instead).
    {"label": "us-virginia-dashscope-domain-exploratory", "host": "dashscope-us.aliyuncs.com", "port": 443,
     "path": "/api-ws/v1/realtime?model=qwen3-omni-flash-realtime-2025-09-15",
     "basis": "official region page lists dashscope-us.aliyuncs.com; realtime path/model pairing NOT documented for legacy domain"},
    # Singapore legacy domain with newest model (docs say newest model requires workspace domain) - exploratory
    {"label": "singapore-legacy-domain-newest-model-exploratory", "host": "dashscope-intl.aliyuncs.com", "port": 443,
     "path": "/api-ws/v1/realtime?model=qwen3.8-omni-flash-realtime",
     "basis": "exploratory: newest model is documented to require workspace-specific domain"},
]


def tcp_connect(host, port, timeout=10):
    t0 = time.perf_counter()
    s = socket.create_connection((host, port), timeout=timeout)
    return s, (time.perf_counter() - t0) * 1000


def proxy_tunnel(proxy_url, host, port, timeout=10):
    from urllib.parse import urlparse
    p = urlparse(proxy_url)
    t0 = time.perf_counter()
    s = socket.create_connection((p.hostname, p.port), timeout=timeout)
    req = f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n"
    s.sendall(req.encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = s.recv(4096)
        if not chunk:
            break
        buf += chunk
    head, _, rest = buf.partition(b"\r\n\r\n")
    status = head.split(b"\r\n", 1)[0].decode("latin1")
    if " 200 " not in status + " ":
        s.close()
        raise RuntimeError(f"proxy CONNECT failed: {status}")
    return s, (time.perf_counter() - t0) * 1000


def probe(target, mode, proxy):
    out = {"label": target["label"], "host": target["host"], "port": target["port"],
           "path": target["path"], "basis": target["basis"], "mode": mode}
    try:
        t0 = time.perf_counter()
        infos = socket.getaddrinfo(target["host"], target["port"], type=socket.SOCK_STREAM)
        out["dns_ips"] = sorted({i[4][0] for i in infos})
        out["dns_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    except Exception as e:
        out["error"] = "dns: " + repr(e)
        return out
    try:
        if mode == "proxy":
            raw, ms = proxy_tunnel(proxy, target["host"], target["port"])
            out["tcp_via_proxy_ms"] = round(ms, 2)
        else:
            raw, ms = tcp_connect(target["host"], target["port"])
            out["tcp_ms"] = round(ms, 2)
        out["local_endpoint"] = list(raw.getsockname()[:2])
        out["peer_endpoint"] = list(raw.getpeername()[:2])
    except Exception as e:
        out["error"] = "connect: " + repr(e)
        return out
    ctx = ssl.create_default_context()
    try:
        t0 = time.perf_counter()
        tls = ctx.wrap_socket(raw, server_hostname=target["host"])
        out["tls_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        out["tls_version"] = tls.version()
        cert = tls.getpeercert()
        out["cert_subject_cn"] = dict(x[0] for x in cert.get("subject", [])).get("commonName")
        out["cert_not_after"] = cert.get("notAfter")
    except Exception as e:
        out["error"] = "tls: " + repr(e)
        try: raw.close()
        except Exception: pass
        return out
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {target['path']} HTTP/1.1\r\nHost: {target['host']}\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
               "User-Agent: M0-validation-probe/1.0\r\n\r\n")
        t0 = time.perf_counter()
        tls.sendall(req.encode())
        buf = b""
        tls.settimeout(10)
        while b"\r\n\r\n" not in buf and len(buf) < 65536:
            chunk = tls.recv(4096)
            if not chunk:
                break
            buf += chunk
        out["ws_upgrade_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        head, _, rest = buf.partition(b"\r\n\r\n")
        lines = head.decode("latin1", "replace").split("\r\n")
        out["http_status_line"] = lines[0] if lines else ""
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        out["response_headers"] = {k: headers[k] for k in
                                   ("upgrade", "connection", "server", "date", "content-type",
                                    "x-request-id", "x-envoy-upstream-service-time") if k in headers}
        # short body: only first line, bounded
        body = rest
        try:
            while len(body) < 600:
                more = tls.recv(600 - len(body))
                if not more:
                    break
                body += more
        except Exception:
            pass
        text = body.decode("utf-8", "replace").replace("\n", " ")[:300]
        out["body_preview"] = text
    except Exception as e:
        out["error"] = "ws: " + repr(e)
    finally:
        try:
            tls.close()
        except Exception:
            pass
    return out


def main():
    results = []
    for t in TARGETS:
        r = probe(t, MODE, PROXY)
        results.append(r)
        print(json.dumps(r, ensure_ascii=False), flush=True)
    print("SUMMARY " + json.dumps({"mode": MODE, "proxy": PROXY if MODE == "proxy" else None,
                                   "targets": len(results)}), flush=True)


if __name__ == "__main__":
    main()
