"""Temporary WebSocket echo server for M0-E (laptop side, uses `websockets`).
Text frames are echoed verbatim; binary frames are echoed verbatim.
Usage: python ws_echo_server.py [port]
"""
import asyncio
import sys
import time

from websockets.asyncio.server import serve

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 18081
stats = {"conns": 0, "text": 0, "binary": 0, "bytes": 0}


async def handler(ws):
    stats["conns"] += 1
    peer = getattr(ws, "remote_address", None)
    print(f"ACCEPT {peer} at {time.strftime('%H:%M:%S')}", flush=True)
    try:
        async for msg in ws:
            if isinstance(msg, (bytes, bytearray)):
                stats["binary"] += 1
                stats["bytes"] += len(msg)
            else:
                stats["text"] += 1
                stats["bytes"] += len(msg.encode())
            await ws.send(msg)
    except Exception as e:
        print("HANDLER_END", repr(e), flush=True)
    print(f"CLOSE {peer} stats={stats}", flush=True)


async def main():
    async with serve(handler, "0.0.0.0", PORT, max_size=1 << 20, ping_interval=20, ping_timeout=20):
        print(f"READY ws_echo_server 0.0.0.0:{PORT} pid={__import__('os').getpid()}", flush=True)
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print(f"STOP stats={stats}", flush=True)
