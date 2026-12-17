# SamsungPi: an old Raspberry Pi 3 and an old TV, now a photo frame

An old TV and a Raspberry Pi 3 that were headed for donation or the trash now play my photo albums full screen, with a slow zoom, a small caption on every photo, a clock, music, a gallery you can browse on the TV, and a phone remote. This repo is the code and the setup guide.

**Start here:** clone this repo, open your AI coding assistant (Claude Code or similar) in the folder, and say:

> Read SETUP.md and help me set up this photo frame on my Raspberry Pi and TV. Ask me for anything you need.

## What you get
- **Every photo fills the whole screen** (cropped around faces, never letterboxed), with a slow zoom and a caption bottom-left (title, one-line fact, place, date).
- **Phone remote** (a small web page served by the Pi, PIN protected, home Wi-Fi only): pick an album, play in shuffle / timeline / by place, next/previous photo, pause, music volume, turn the TV on and off, nightly TV sleep schedule.
- **Advanced card in the remote**: "Clear TV pop-ups" (restarts the desktop panel) and "Restart Pi" (asks first), so you do not need a keyboard or a trip to the Pi.
- **Remembers mute and volume**: the remote saves them to a small file and the music script reads it at start, so a restart comes back the way you left it.
- **Album gallery on the TV**: when you open the album list on your phone, the TV shows a grid of covers that scrolls with your phone. Picking an album shows a title card, then the photos.
- **Clock** top-right that turns dark or light to stay readable on each photo.
- **TV power over HDMI-CEC**: the Pi can switch the TV off and on, by hand from the phone or on a schedule you set (I have not yet confirmed a full unattended night).

## What you need
- A Raspberry Pi 3 (what I used) or newer, a microSD card, a good 5 V power supply, an HDMI cable.
- A TV or display with HDMI input (CEC makes on/off work; Samsung calls it Anynet+).
- A computer (I used a Mac) to prepare albums: Python 3, ffmpeg, Pillow, numpy, OpenCV.
- Your photos. Claude (or you) writes the captions.

## What is in here
| File | What it does |
|---|---|
| `remote.py` | Phone remote and server on the Pi (Python standard library only) |
| `tv_overlay.py` | Clock, album grid and title card drawn on the TV through mpv |
| `anim.py`, `anim_trip.py` | Turn photos into 16-second zoom clips with captions (face-aware full-screen crop) |
| `make_album.py` | Make an album folder from a list of photos and captions |
| `clock_colors.py` | Measure each clip so the clock text is dark or light |
| `pi/` | `frame.sh` (starts the slideshow), `music-player.sh`, `tv-power.sh`, the systemd unit, the autostart file |
| `sample/`, `trips/sample/` | A six-photo demo album (public-domain photos) with its finished clips |
| `SETUP.md` | Step-by-step guide, written so an AI assistant can follow it |

## Honest notes
- **720p is the default.** On my Pi 3, 720p zoom clips dropped no frames. 1080p zoom clips dropped frames, and the Pi also reported low power at the time. I did not isolate the cause (the Pi 3 or the power supply). 1080p stills (no animation) are the other option.
- Captions and facts are written by an AI from the photo and its metadata. Read them before you trust them, especially species and place names.
- Built and run on Raspberry Pi OS (Debian 13 "Trixie", labwc/Wayland) with mpv 0.40. `SETUP.md` has not yet been followed from scratch on a fresh Pi, so expect small fixes. Picking and captioning photos was done with an AI assistant; this repo contains the tools that crop, animate and play them, not a picking script.
- The phone remote is meant for your home network only. Do not expose it to the internet. See `SECURITY.md`.
- A PIN protects it, and HTTPS is optional (plain HTTP works on a trusted home network). The Telegram forgot-PIN link is optional and shows only if you configure it.

## License
MIT. Sample photos are public domain or CC0 (see `sample/CREDITS.md`). Fonts and music are not included; use your own.
