#!/bin/bash
# Photo frame: 720p output (smooth on a Pi 3), shuffled loop of animated clips.
export XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-0
sleep 5
wlr-randr --output HDMI-A-1 --mode $(python3 /home/pi/remote.py --display-mode)
python3 /home/pi/remote.py --make-playlist >/dev/null
exec mpv --fs --no-audio --loop-playlist=inf --profile=fast --gpu-api=opengl --hwdec=no --no-osc --no-input-default-bindings --cursor-autohide=always --really-quiet --input-ipc-server=/tmp/frame.sock --playlist=/home/pi/trips/current/playlist.m3u
