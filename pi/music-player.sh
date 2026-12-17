#!/bin/bash
# Optional background music: shuffled loop of ~/music/*.mp3 through HDMI (the TV).
# Put your own (licensed) music in ~/music. Find your HDMI audio sink id with: wpctl status
HDMI_SINK=${HDMI_SINK:-35}
export XDG_RUNTIME_DIR=/run/user/1000
sleep 8
wpctl set-default "$HDMI_SINK" 2>/dev/null
wpctl set-volume "$HDMI_SINK" 0.3 2>/dev/null
# restore mute and volume as last set from the phone remote (music-state.json)
VOL=50; MUTE=no
if [ -f ~/music-state.json ]; then
  VOL=$(python3 -c "import json,os;print(int(json.load(open(os.path.expanduser('~/music-state.json'))).get('volume',50)))" 2>/dev/null || echo 50)
  MUTE=$(python3 -c "import json,os;print('yes' if json.load(open(os.path.expanduser('~/music-state.json'))).get('mute') else 'no')" 2>/dev/null || echo no)
fi
exec mpv --no-video --shuffle --loop-playlist=inf --volume=$VOL --mute=$MUTE --really-quiet --input-ipc-server=/tmp/music.sock ~/music/*.mp3
