#!/bin/bash
# Optional background music: shuffled loop of ~/music/*.mp3 through HDMI (the TV).
# Put your own (licensed) music in ~/music. Find your HDMI audio sink id with: wpctl status
HDMI_SINK=${HDMI_SINK:-35}
export XDG_RUNTIME_DIR=/run/user/1000
sleep 8
wpctl set-default "$HDMI_SINK" 2>/dev/null
wpctl set-volume "$HDMI_SINK" 0.3 2>/dev/null
exec mpv --no-video --shuffle --loop-playlist=inf --volume=50 --really-quiet --input-ipc-server=/tmp/music.sock ~/music/*.mp3
