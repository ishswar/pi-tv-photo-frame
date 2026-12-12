#!/usr/bin/env python3
"""Shared pieces for the clip builder: caption drawing, the "current" photo look, sizes (1280x720, 24 fps, 16 s).
Library for anim_trip.py; run `anim_trip.py trips/<album>` to build an album."""
import json, os, subprocess, sys
from PIL import Image, ImageOps, ImageDraw, ImageFont, ImageFilter, ImageEnhance
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "clips720"); WORK = os.path.join(HERE, "work")
W, H, FPS, SECS = 1280, 720, 24, 16
# Caption font: set FRAME_FONT to any serif .ttf/.ttc. Falls back to Baskerville (macOS), DejaVu Serif (most Linux), then Pillow's default.
_CANDIDATES = [os.environ.get("FRAME_FONT", ""), "/System/Library/Fonts/Supplemental/Baskerville.ttc",
               "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/dejavu/DejaVuSerif.ttf"]
B = next((p for p in _CANDIDATES if p and os.path.exists(p)), None)
def _font(size, idx):
    if not B: return ImageFont.load_default(size)
    try: return ImageFont.truetype(B, size, index=idx)
    except OSError: return ImageFont.truetype(B, size)      # plain .ttf has no collection index
fN = _font(36, 4); fF = _font(21, 2); fS = _font(15, 0)
GOLD, CREAM = (214, 190, 140), (236, 228, 210)
def enhance(im):
    im = ImageOps.autocontrast(im, cutoff=0.3, preserve_tone=True)
    im = ImageEnhance.Color(im).enhance(1.12); im = ImageEnhance.Contrast(im).enhance(1.05)
    return im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=65, threshold=2))
def wrap(dr, text, font, width):
    out, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if dr.textlength(t, font=font) <= width: cur = t
        else: out.append(cur); cur = w
    return out + [cur]
def spaced(dr, xy, text, font, fill, track):
    x, y = xy
    for ch in text:
        dr.text((x, y), ch, font=font, fill=fill); x += dr.textlength(ch, font=font) + track
def shadow(dr, xy, text, font, fill):
    dr.text((xy[0] + 1, xy[1] + 1), text, font=font, fill=(0, 0, 0)); dr.text(xy, text, font=font, fill=fill)
def caption(s, k=1.0):
    """Bottom-left caption on a soft dark veil. k scales everything (1.0 = 1280x720, 1.5 = 1920x1080)."""
    w, h = int(W * k), int(H * k)
    fN2, fF2, fS2 = ((_font(int(36 * k), 4), _font(int(21 * k), 2), _font(int(15 * k), 0)) if k != 1 else (fN, fF, fS))
    veil = Image.new("L", (w, h), 0); ImageDraw.Draw(veil).rounded_rectangle([int(-140 * k), h - int(235 * k), int(600 * k), h + int(140 * k)], radius=int(110 * k), fill=220)
    veil = veil.filter(ImageFilter.GaussianBlur(48 * k))
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0)); img.paste((0, 0, 0, 255), (0, 0), veil)
    dr = ImageDraw.Draw(img); x, tw = int(44 * k), int(450 * k)
    name = wrap(dr, s["name"], fN2, tw); fact = wrap(dr, s["fact"], fF2, tw)
    same = s["place"].strip().lower() == s["name"].strip().lower()      # don't repeat the title as the place
    dot = lambda a, b: "  \u00b7  ".join(x for x in (a, b) if x).upper()      # no dangling dot when the date is empty
    lines = ([] if same else [s["place"].upper()]) + [dot(s["region"], s["date"])] if s.get("region") else [dot(s["place"], s["date"])]
    lines = [ln for ln in lines if ln]
    hh = int((len(name) * 42 + 18 + len(fact) * 28 + 12 + 20 + 20 * max(0, len(lines) - 1)) * k)
    y = h - int(38 * k) - hh
    for ln in name: shadow(dr, (x, y), ln, fN2, (255, 255, 255)); y += int(42 * k)
    y += int(4 * k); dr.rectangle([x, y, x + int(40 * k), y + max(2, int(2 * k))], fill=GOLD); y += int(12 * k)
    for ln in fact: shadow(dr, (x, y), ln, fF2, CREAM); y += int(28 * k)
    y += int(10 * k)
    for i, ln in enumerate(lines):
        spaced(dr, (x, y), ln, fS2, GOLD if i == 0 else (190, 170, 130), 1.6 * k); y += int(20 * k)
    return img
def build(s):
    os.makedirs(OUT, exist_ok=True); os.makedirs(WORK, exist_ok=True)
    pid = s["id"]
    im = enhance(ImageOps.fit(ImageOps.exif_transpose(Image.open(s["src"])).convert("RGB"), (2560, 1440), Image.LANCZOS, centering=(0.5, 0.36)))
    im.save(os.path.join(WORK, pid + "-p720.png")); caption(s).save(os.path.join(WORK, pid + "-c720.png"))
    n = FPS * SECS; z = f"1+0.10*on/{n}" if int(pid) % 2 else f"1.10-0.10*on/{n}"
    vf = (f"[0:v]scale=5120:2880:flags=lanczos,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={FPS}[p];"
          f"[p][1:v]overlay=0:0,fade=t=in:st=0:d=1,fade=t=out:st={SECS-1}:d=1,format=yuv420p")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", os.path.join(WORK, pid + "-p720.png"),
                    "-loop", "1", "-i", os.path.join(WORK, pid + "-c720.png"), "-filter_complex", vf, "-t", str(SECS), "-r", str(FPS),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-profile:v", "high", "-level", "4.0",
                    "-movflags", "+faststart", "-an", os.path.join(OUT, pid + ".mp4")], check=True)
    print("built", pid, flush=True)
if __name__ == "__main__":
    ids = sys.argv[1:]
    for s in json.load(open(os.path.join(HERE, "slides.json"))):
        if ids and s["id"] not in ids: continue
        if not ids and os.path.exists(os.path.join(OUT, s["id"] + ".mp4")): continue
        build(s)
