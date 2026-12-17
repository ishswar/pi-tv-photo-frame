# Setup guide (written for a person or an AI assistant to follow)

Goal: a Raspberry Pi 3 plays animated photo albums on a TV, with a phone remote. Work step by step, check each step, and ask the owner for anything you cannot find out (the Pi's address, the TV brand, the photo folder). Never print the owner's PIN or Wi-Fi password.

**Status: written from a working setup, but not yet followed from scratch on a fresh Pi. Expect small fixes. Paths assume the Pi user is `pi` (home `/home/pi`, user id 1000).**

## 0. Rules for the assistant
- Do not publish, post or push anything the owner has not approved. Keep photos and captions private.
- Every photo must fill the whole TV screen (cropped around faces). Never letterbox or add a blurred background.
- Look at real output (frames, screenshots) before saying something works.
- Photos of strangers stay out of albums.
- Before installing anything, check what is already there (`python3 --version`, `ffmpeg -version`, `ssh pi true`), tell the owner what is missing, and ask before installing it.

## 1. Prepare the Pi
1. Flash Raspberry Pi OS (64-bit, **Desktop**, Debian 13 "Trixie") with the Raspberry Pi Imager. Set user `pi`, enable SSH, join your Wi-Fi, set your time zone. Enable desktop auto-login (`sudo raspi-config` > System Options > Boot / Auto Login > Desktop Autologin), because the slideshow starts from the desktop session. Give the Pi a fixed address in your router. Add a `Host pi` entry to `~/.ssh/config` on your computer.
2. `sudo apt update && sudo apt install -y mpv python3-pil python3-numpy wlr-randr v4l-utils`
3. Fonts: the code uses a serif font for the clock, grid and captions. DejaVu Serif (already on the Desktop image) is used if nothing else is set. For a nicer look install a serif font on the Pi (for example Libre Baskerville, free): copy the file to `~/.local/share/fonts/`, run `fc-cache -f`, and edit the line that starts `tv_overlay.py` in `pi/labwc-autostart` (before copying it in step 3) to set `FRAME_FONT=<path to the file>` (grid and title card) and `FRAME_OSD_FONT="Libre Baskerville"` (the clock, a font name). On your computer set `FRAME_FONT` the same way for the captions (`anim.py`).
4. Run these on the Pi, and make the edits in this repo before the copy in section 3. A few values are specific to my TV and may need changing: the HDMI output name `HDMI-A-1` in `pi/frame.sh` and in `remote.py` (run `wlr-randr`), the TV's CEC address `phys-addr=2.0.0.0` in `tv-power.sh` (run `cec-ctl -d /dev/cec0 --playback` and read the physical address), and the audio sink number in `music-player.sh` (run `wpctl status`).

## 2. Prepare your computer (Mac or Linux)
Your computer prepares each album once; the Pi only plays the finished clips. You need:
- a recent Python 3 (Pillow, NumPy and OpenCV are installed into a virtual environment in step 1 below, so nothing is installed system-wide)
- ffmpeg (Mac: `brew install ffmpeg`; Debian or Ubuntu: `sudo apt install ffmpeg`)
- SSH access to the Pi (`ssh pi` should work after section 1)
- your photos as JPEG (convert iPhone HEIC photos first, see step 1)

Check these first and tell the owner what is missing before installing anything.

1. `python3 -m venv .venv && .venv/bin/pip install pillow numpy "opencv-python-headless<5"`; install ffmpeg. iPhone HEIC photos must be converted to JPEG first (on a Mac: `sips -s format jpeg -Z 2800 in.heic --out out.jpg`).
2. The demo album already has finished clips in `trips/sample/clips`. To rebuild it from the sample photos: delete `trips/sample/clips`, then run `.venv/bin/python make_album.py sample "Sample: National Parks" sample/captions.json "Demo album"` followed by `.venv/bin/python anim_trip.py trips/sample`. To make your own album: write a captions file like `sample/captions.json`, then `.venv/bin/python make_album.py <id> "<Name>" captions.json` and `.venv/bin/python anim_trip.py trips/<id>`. Set `"look"` in `trips/<id>/trip.json` to `film` (default, soft and warm) or `current` (a little sharper).
3. Measure the clock colours: `.venv/bin/python clock_colors.py <id>` (writes `trips/<id>/clock.json`).

## 3. Copy to the Pi
```
scp remote.py tv_overlay.py pi/frame.sh pi/music-player.sh pi/tv-power.sh pi:~/
scp pi/frame-remote.service pi:~/
ssh pi 'chmod +x ~/frame.sh ~/music-player.sh ~/tv-power.sh; mkdir -p ~/trips ~/music ~/.config/labwc'
rsync -a --exclude src --exclude work trips/sample pi:~/trips/
scp pi/labwc-autostart pi:~/.config/labwc/autostart
ssh pi 'ln -sfn ~/trips/sample ~/trips/current'
```
Put your own licensed music files (mp3) in `~/music` on the Pi, or delete the `music-player.sh` line from `~/.config/labwc/autostart`.
Test from a desktop session on the Pi: `mpv --fs ~/trips/sample/clips/01.mp4`.

## 4. Phone remote
```
ssh pi 'python3 ~/remote.py --set-pin <your-PIN>'     # pick a PIN of 8 or more digits; it is stored as a salted hash
ssh pi 'sudo cp ~/frame-remote.service /etc/systemd/system/ && sudo systemctl enable --now frame-remote'
```
Without certificates it serves plain HTTP on port 8490 (`http://<pi-address>:8490`), which is acceptable on a trusted home network. If you want HTTPS, put `fullchain.pem` and `privkey.pem` in `~/certs/` on the Pi; it then serves on port 443. How you obtain a certificate is up to you. Read `SECURITY.md` first.
The optional "Forgot PIN" link appears only if `~/telegram.conf` (`{"token": ..., "chat_id": ...}`) exists.

## 5. TV on/off (optional)
The nightly schedule is off until you create `~/schedule.json`. It needs HDMI-CEC on the TV (Samsung calls it Anynet+). Test (run `cec-ctl -d /dev/cec0 --playback` once first; after every boot the Pi has no CEC address until you do, and `tv-power.sh` does this for you): `cec-ctl -d /dev/cec0 --to 0 --standby`, then `cec-ctl -d /dev/cec0 --to 0 --image-view-on`. Copy `pi/schedule.json.example` to `~/schedule.json` on the Pi (`scp pi/schedule.json.example pi:schedule.json`) and edit the times (they use the Pi's time zone). The remote's "Screen" card controls it. The Pi 3 itself cannot sleep or wake; only the TV is switched.

## 6. Start it
Reboot the Pi. The slideshow, music and overlay start from the autostart file. Open the phone page, log in with the PIN, pick an album.

## 7. Adding your own albums
1. Pick photos: drop near-duplicates (keep the sharpest), drop dark or blurry shots, look at contact sheets. (This repo does not include a picking script; I did this step by asking an AI assistant.)
2. Write captions (title, one plain sentence, place, date) from what is really in the photo; do not guess. Read them yourself.
3. `make_album.py`, `anim_trip.py`, `clock_colors.py`, then `rsync -a --exclude src --exclude work trips/<id> pi:~/trips/`. Copy the clips and thumbs first and the JSON files last, so the album only appears once complete.

## 8. Known limits
- **Resolution:** 720p zoom clips play with no dropped frames on my Pi 3. 1080p zoom clips dropped frames, and the Pi reported low power at the time. I did not find out whether the Pi 3 or the power supply is the limit. 1080p still photos with no animation are an option I tried and that works.
- The album grid shows 12 albums at a time and scrolls with your phone when there are more.
- The clock switches between dark and light text from a brightness measurement; a corner that is half bright and half dark can still be hard to read.
- Resume (continue where you stopped) works in timeline and by-place order, not in shuffle.
