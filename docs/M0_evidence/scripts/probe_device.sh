#!/bin/bash
# M0-A read-only device probe. No service changes, no audio playback/record.
echo "===== PROBE TIME ====="; date -Iseconds
echo "===== UNAME ====="; uname -a
echo "===== OS-RELEASE ====="; cat /etc/os-release
echo "===== MODEL ====="; cat /proc/device-tree/model 2>/dev/null; echo
echo "===== LSCPU ====="; lscpu | head -40
echo "===== MEM ====="; free -h
echo "===== DISK ====="; df -h / /tmp /var /run 2>/dev/null
echo "===== HOSTNAME/IPS ====="; hostname; hostname -I
echo "===== IP ADDR ====="; ip -4 addr
echo "===== IP ROUTE ====="; ip route
echo "===== ALSA CARDS ====="; cat /proc/asound/cards
echo "===== ALSA PCM ====="; cat /proc/asound/pcm
echo "===== ALSA DEVICES ====="; cat /proc/asound/devices
echo "===== ALSA MODULES ====="; lsmod | grep -Ei 'snd|aic|i2s|rk8' || true
echo "===== ARECORD -l ====="; arecord -l
echo "===== APLAY -l ====="; aplay -l
echo "===== ARECORD -L ====="; arecord -L 2>&1
echo "===== APLAY -L ====="; aplay -L 2>&1
echo "===== MIXER S controls (aic3104) ====="; amixer -D hw:CARD=aic3104 scontrols 2>&1
echo "===== MIXER S controls (card 1) ====="; amixer -c 1 scontrols 2>&1
echo "===== MIXER CONTENTS (aic3104) ====="; amixer -D hw:CARD=aic3104 contents 2>&1
echo "===== /etc/asound.conf ====="; ls -l /etc/asound.conf /root/.asoundrc /home/radxa/.asoundrc 2>&1; cat /etc/asound.conf 2>&1
echo "===== SND OPEN FDS (proc) ====="
for p in /proc/[0-9]*; do
  for fd in "$p"/fd/*; do
    tgt=$(readlink "$fd" 2>/dev/null) || continue
    case "$tgt" in /dev/snd/*|/dev/dsp*|*alsa*) echo "PID ${p#/proc/} $(tr '\0' ' ' < "$p/cmdline" 2>/dev/null | cut -c1-160) -> $tgt";; esac
  done
done
echo "===== FUSER /dev/snd ====="; (command -v fuser >/dev/null && fuser -v /dev/snd/* 2>&1) || echo "fuser missing"
echo "===== LSOF /dev/snd ====="; (command -v lsof >/dev/null && lsof /dev/snd/* 2>&1) || echo "lsof missing"
echo "===== AUDIO-RELATED PROCESSES ====="; ps -eo pid,ppid,user,pcpu,pmem,rss,etime,nice,args --sort=-pcpu | head -40
echo "===== AUDIO-RELATED PROCESSES (filter) ====="; ps -eo pid,ppid,user,pcpu,pmem,rss,etime,args | grep -Ei 'arecord|aplay|duck|mediad|padd|robotd|vosk|pulse|pipewire|webrtc|audio' | grep -v grep
echo "===== PROCESS TREE (audio) ====="; ps -eo pid,ppid,user,args --forest | grep -Ei 'duck|mediad|padd|robotd|arecord|aplay' | grep -v grep
echo "===== SYSTEMCTL IS-ACTIVE ====="; for s in duck-echo mediad padd robotd microduck-studio tofd configd; do printf "%-20s " "$s"; systemctl is-active "$s" 2>&1; done
echo "===== SYSTEMCTL STATUS duck-echo ====="; systemctl status duck-echo --no-pager -l 2>&1 | head -60
echo "===== SYSTEMCTL STATUS mediad ====="; systemctl status mediad --no-pager -l 2>&1 | head -60
echo "===== SYSTEMCTL CAT duck-echo ====="; systemctl cat duck-echo --no-pager 2>&1
echo "===== SYSTEMCTL CAT mediad ====="; systemctl cat mediad --no-pager 2>&1
echo "===== SYSTEMCTL SHOW duck-echo ====="; systemctl show duck-echo -p MainPID,ActiveState,SubState,ExecMainStatus,MemoryCurrent,CPUUsageNSec,NRestarts,Environment 2>&1
echo "===== DUCK-ECHO JOURNAL (last boot, 150) ====="; journalctl -u duck-echo -b --no-pager -n 150 2>&1
echo "===== MEDIAD JOURNAL (last boot, 80) ====="; journalctl -u mediad -b --no-pager -n 80 2>&1
echo "===== /opt/duck-echo LIST ====="; ls -la /opt/duck-echo /opt/duck-echo/* 2>&1 | head -80
echo "===== /run/duck-echo ====="; ls -la /run/duck-echo 2>&1; for f in /run/duck-echo/*.json /run/duck-echo/*.sock; do [ -e "$f" ] && echo "-- $f"; done
echo "===== DUCK-ECHO CONTROL SOCKET CLIENT (help/state) ====="
python3 - <<'PY' 2>&1
import socket, json
s=socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
try:
    s.settimeout(3); s.connect('/run/duck-echo/control.sock')
    s.sendall(b'{"op":"state"}\n')
    print('resp:', s.recv(8192).decode('utf-8','replace')[:2000])
except Exception as e:
    print('control.sock probe error:', repr(e))
finally:
    s.close()
PY
echo "===== SS LISTEN ====="; ss -tulnp 2>&1
echo "===== SS ESTABLISHED ====="; ss -tnp state established 2>&1 | head -30
echo "===== NET CHECK ====="; ip -s link show wlan0 2>&1; iw dev wlan0 link 2>&1 || true
echo "===== THERMAL ====="; for z in /sys/class/thermal/thermal_zone*; do echo -n "$(cat $z/type 2>/dev/null): "; cat $z/temp 2>/dev/null; done
echo "===== BOOT/SERVICE RESTART COUNT ====="; systemctl show duck-echo mediad robotd padd -p Id -p NRestarts -p ActiveEnterTimestamp 2>&1
echo "===== END ====="
