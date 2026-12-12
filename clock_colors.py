#!/usr/bin/env python3
"""Measure how bright the top-right corner of every clip is, for the on-screen clock.

Writes clock.json into each trip folder: {"<clip id>": brightness 0..1}. The Pi's tv_overlay.py reads it
and shows black text on bright corners and white text on dark ones (threshold set on the Pi).
Run on your computer (needs ffmpeg and numpy), then copy each clock.json to the same trip folder on the Pi:

    .venv/bin/python clock_colors.py
    scp trips/<trip>/clock.json pi:/home/pi/trips/<trip>/clock.json
"""
import json, os, subprocess, sys
import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
# the clock sits top-right: x 87-98 %, y 3-14 % of the frame (a little larger than the text itself)
CROP = "crop=iw*0.11:ih*0.11:iw*0.87:ih*0.03"
W, H = 16, 12

def find_trips():
    """trips/<name>/ with a slides.json -> (slides.json, clips folder from trip.json 'clips_dir')."""
    out = {}
    base = os.path.join(ROOT, "trips")
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        d = os.path.join(base, name)
        if os.path.exists(os.path.join(d, "slides.json")):
            meta = json.load(open(os.path.join(d, "trip.json"))) if os.path.exists(os.path.join(d, "trip.json")) else {}
            out[name] = (os.path.join(d, "slides.json"), os.path.join(d, meta.get("clips_dir", "clips")))
    return out


def brightness(clip: str) -> float:
    """Mean brightness (0 black .. 1 white, linear light) of the corner over the whole clip."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", clip, "-vf", f"fps=2,{CROP},scale={W}:{H},format=gray",
         "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    px = np.frombuffer(raw, dtype=np.uint8).astype(float) / 255.0
    return float(np.mean(px ** 2.2)) if px.size else 0.0      # gamma-decode, then average


def main() -> None:
    only = sys.argv[1:]                       # optional: only these trips, e.g. clock_colors.py sample
    for trip, (slides, clips) in find_trips().items():
        if only and trip not in only:
            continue
        ids = [str(s["id"]) for s in json.load(open(slides))]
        out = {}
        for i in ids:
            clip = os.path.join(clips, f"{i}.mp4")
            if os.path.exists(clip):
                out[i] = round(brightness(clip), 3)
        path = os.path.join(os.path.dirname(slides), "clock.json")
        json.dump(out, open(path, "w"), indent=0)
        if not out:
            print(f"{trip}: no clips yet, skipped"); continue
        vals = np.array(list(out.values()))
        print(f"{trip}: {len(out)} clips, brightness min {vals.min():.2f} median {np.median(vals):.2f} max {vals.max():.2f} -> {path}")


if __name__ == "__main__":
    main()
