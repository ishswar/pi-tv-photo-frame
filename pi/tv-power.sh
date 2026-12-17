#!/bin/bash
# tv-power.sh off|on : pause/resume photos+music and put the TV in standby / wake it (HDMI-CEC, Samsung Anynet+)
ipc() { python3 - "$1" "$2" <<P
import socket, json, sys
try:
    s = socket.socket(socket.AF_UNIX); s.settimeout(3); s.connect(sys.argv[1])
    s.sendall((json.dumps({"command": ["set_property", "pause", sys.argv[2] == "1"]}) + "\n").encode())
except Exception:
    pass
P
}
C="cec-ctl -d /dev/cec0 --playback"
# the CEC adapter has no address after a boot until it is set up as a playback device; without this the standby is never delivered
cec-ctl -d /dev/cec0 --playback >/dev/null 2>&1
case "$1" in
  off) ipc /tmp/frame.sock 1; ipc /tmp/music.sock 1; cec-ctl -d /dev/cec0 --to 0 --standby ;;
  on)  cec-ctl -d /dev/cec0 --to 0 --image-view-on; sleep 2; cec-ctl -d /dev/cec0 --to 0 --active-source phys-addr=2.0.0.0
       sleep 20; ipc /tmp/frame.sock 0; ipc /tmp/music.sock 0 ;;
  *) echo "usage: tv-power.sh off|on"; exit 1 ;;
esac
