#!/bin/bash
# M0-G resource observation while exercising mic capture + speaker playback.
# read-only except writing temp wav files under /tmp/microduck-m0
set -u
DEV='plughw:CARD=aic3104,DEV=0'
mkdir -p /tmp/microduck-m0
START=$(date +%s)
echo "===== BEFORE $(date -Iseconds) ====="
cat /proc/loadavg; free -m | head -3
echo "--- services / restarts ---"
for s in duck-echo mediad padd robotd microduck-studio tofd configd; do printf "%-18s active=%-8s " "$s" "$(systemctl is-active $s)"; systemctl show -p NRestarts --value $s | sed 's/^/NRestarts=/'; done
echo "--- top processes ---"
ps -eo pid,user,pcpu,pmem,rss,comm --sort=-rss | head -12
echo "--- thermal ---"; for z in /sys/class/thermal/thermal_zone*; do printf "%s=%s " "$(cat $z/type)" "$(cat $z/temp)"; done; echo
echo "--- duck-echo status ---"
python3 - <<'PY'
import socket
try:
    s=socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(3); s.connect('/run/duck-echo/control.sock'); s.sendall(b'{"method":"status"}\n'); print(s.recv(4096).decode().strip()); s.close()
except Exception as e: print('ERR', repr(e))
PY
echo "--- snd fds ---"
for p in /proc/[0-9]*; do for fd in "$p"/fd/*; do t=$(readlink "$fd" 2>/dev/null) || continue; case "$t" in /dev/snd/*) echo "PID ${p#/proc/} $(tr '\0' ' ' < $p/cmdline | cut -c1-70) -> $t";; esac; done; done
echo "===== SAMPLER (14s) ====="
python3 - <<'PY' > /tmp/microduck-m0/m0g_samples.csv &
import time
def cpu():
    p=open('/proc/stat').readline().split()[1:]
    idle=int(p[3])+int(p[4]); total=sum(int(x) for x in p)
    return idle,total
def memavail():
    for l in open('/proc/meminfo'):
        if l.startswith('MemAvailable:'): return int(l.split()[1])//1024
    return -1
def temp():
    out=[]
    for z in ('/sys/class/thermal/thermal_zone0/temp','/sys/class/thermal/thermal_zone1/temp'):
        try: out.append(int(open(z).read().strip())//1000)
        except Exception: out.append(-1)
    return out
print('t_s,cpu_pct,mem_available_mb,mem_used_mb,temp0_c,temp1_c,load1')
i0,t0=cpu()
total_mem=[int(l.split()[1])//1024 for l in open('/proc/meminfo') if l.startswith('MemTotal:')][0]
start=time.time()
while time.time()-start < 14:
    time.sleep(0.5)
    i1,t1=cpu(); dt=t1-t0; di=i1-i0
    used = total_mem - memavail()
    tc=temp()
    load1=float(open('/proc/loadavg').read().split()[0])
    print(f"{time.time()-start:.1f},{(1-di/dt)*100 if dt else 0:.1f},{memavail()},{used},{tc[0]},{tc[1]},{load1:.2f}", flush=True)
    i0,t0=i1,t1
PY
SAMP=$!
sleep 0.8
echo "t=0.8 arecord 4s $(date +%H:%M:%S.%N)"
arecord -D $DEV -f S16_LE -c 2 -r 48000 -d 4 -q /tmp/microduck-m0/m0g_rec.wav; echo "arecord rc=$? $(date +%H:%M:%S.%N)"
sleep 1.0
echo "t~6 aplay 2s $(date +%H:%M:%S.%N)"
aplay -D $DEV -q /tmp/microduck-m0/speaker_test_2s.wav; echo "aplay rc=$? $(date +%H:%M:%S.%N)"
wait $SAMP
echo "===== SAMPLES ====="; cat /tmp/microduck-m0/m0g_samples.csv
echo "===== AFTER $(date -Iseconds) ====="
cat /proc/loadavg; free -m | head -3
echo "--- services / restarts ---"
for s in duck-echo mediad padd robotd microduck-studio tofd configd; do printf "%-18s active=%-8s " "$s" "$(systemctl is-active $s)"; systemctl show -p NRestarts --value $s | sed 's/^/NRestarts=/'; done
echo "--- duck-echo status ---"
python3 - <<'PY'
import socket
try:
    s=socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(3); s.connect('/run/duck-echo/control.sock'); s.sendall(b'{"method":"status"}\n'); print(s.recv(4096).decode().strip()); s.close()
except Exception as e: print('ERR', repr(e))
PY
echo "--- snd fds ---"
for p in /proc/[0-9]*; do for fd in "$p"/fd/*; do t=$(readlink "$fd" 2>/dev/null) || continue; case "$t" in /dev/snd/*) echo "PID ${p#/proc/} $(tr '\0' ' ' < $p/cmdline | cut -c1-70) -> $t";; esac; done; done
echo "--- journal since test start (errors/warnings only) ---"
journalctl -u duck-echo -u mediad -u robotd -u padd -u microduck-studio --since "@$START" --no-pager 2>&1 | grep -Ei 'error|fail|exception|warn|underrun|overrun|xrun|busy' | tail -30 || echo "(no matching error/warn lines)"
echo "--- journal since test start (tail all) ---"
journalctl -u duck-echo -u mediad -u robotd -u padd --since "@$START" --no-pager 2>&1 | tail -20
echo "--- network ---"
ip -s link show wlan0 | tail -4
echo "===== DONE $(date -Iseconds) ====="
