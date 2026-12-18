#!/bin/bash
echo "host: $(hostname)"; date -Iseconds; uptime -p
echo "--- ips ---"; ip -4 -o addr show | awk '{print $2, $4}'; ip route | head -5
echo "--- services ---"; for s in duck-echo mediad padd robotd microduck-studio; do printf "%-18s " "$s"; systemctl is-active "$s"; done
echo "--- duck-echo status ---"
python3 - <<'PY'
import socket
try:
    s=socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(3); s.connect('/run/duck-echo/control.sock'); s.sendall(b'{"method":"status"}\n'); print(s.recv(4096).decode().strip()); s.close()
except Exception as e: print('ERR', repr(e))
PY
echo "--- snd fds ---"
for p in /proc/[0-9]*; do for fd in "$p"/fd/*; do t=$(readlink "$fd" 2>/dev/null) || continue; case "$t" in /dev/snd/*) echo "PID ${p#/proc/} $(tr '\0' ' ' < $p/cmdline | cut -c1-80) -> $t";; esac; done; done
ps -eo pid,args | grep -E 'arecord|aplay' | grep -v grep || echo "no arecord/aplay"
echo "--- audio card ---"; cat /proc/asound/cards | head -6
echo "--- thermal ---"; for z in /sys/class/thermal/thermal_zone*; do echo "$(cat $z/type): $(cat $z/temp)"; done
echo "--- wifi ---"; ip -s link show wlan0 2>/dev/null | head -8
echo "--- temp dir ---"; ls -ld /tmp/microduck-m0 2>&1
