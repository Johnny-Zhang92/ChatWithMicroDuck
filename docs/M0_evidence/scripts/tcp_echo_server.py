"""Temporary TCP echo server for M0-E validation (laptop side).
Usage: python tcp_echo_server.py [port]
Echoes every byte back on the same connection. Logs byte counts on exit.
"""
import asyncio
import sys
import time

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 18080
total = {"bytes": 0, "conns": 0}


async def handle(reader, writer):
    peer = writer.get_extra_info("peername")
    conn_bytes = 0
    total["conns"] += 1
    t0 = time.time()
    print(f"ACCEPT {peer} at {time.strftime('%H:%M:%S')}", flush=True)
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            conn_bytes += len(data)
            total["bytes"] += len(data)
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
        print(f"CLOSE {peer} bytes={conn_bytes} dur={time.time()-t0:.2f}s total_bytes={total['bytes']}", flush=True)


async def main():
    server = await asyncio.start_server(handle, "0.0.0.0", PORT)
    print(f"READY tcp_echo_server 0.0.0.0:{PORT} pid={__import__('os').getpid()}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print(f"STOP total={total}", flush=True)
