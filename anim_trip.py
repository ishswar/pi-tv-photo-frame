#!/usr/bin/env python3
"""Build animated clips + thumbnails for one trip folder (trips/<name>/ with slides.json and src/).
  anim_trip.py trips/<album>          build missing clips
  anim_trip.py trips/<album> 03 07    rebuild those ids

LOOK: set "look" in trip.json to "film" (default: soft, warm, lifted blacks, light vignette), "soft" or "current" (a little sharper).
RULE: every photo FILLS the whole TV screen, always. There is no fit/letterbox/blurred-backdrop mode.
Portrait photos are cropped to 16:9 around the faces (OpenCV), and any clip where a face would be cut is written to
<trip>/fillcheck.json so it can be reviewed or swapped for a landscape shot.
"""
import json, os, subprocess, sys
import cv2, numpy as np
from PIL import Image, ImageOps
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import anim
W, H, FPS, SECS = anim.W, anim.H, anim.FPS, anim.SECS
CASC = [cv2.CascadeClassifier(cv2.data.haarcascades + n) for n in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml", "haarcascade_profileface.xml")]


def looks(im, look):
    """current = the original enhance (sharpening on); soft = no extra sharpening, gentle; film = soft + warm, lifted blacks, light vignette."""
    from PIL import ImageEnhance, ImageFilter, ImageChops
    if look == "current":
        return anim.enhance(im)
    im = ImageOps.autocontrast(im, cutoff=0.2, preserve_tone=True)
    im = ImageEnhance.Color(im).enhance(1.04)
    if look == "soft":
        return im.filter(ImageFilter.GaussianBlur(0.6))
    r, g, b = im.split()
    r = r.point(lambda v: min(255, int(v * 1.03 + 4))); b = b.point(lambda v: int(v * 0.96 + 3)); g = g.point(lambda v: int(v * 1.0 + 3))
    im = Image.merge("RGB", (r, g, b))
    im = ImageEnhance.Contrast(im).enhance(0.95).filter(ImageFilter.GaussianBlur(0.9))
    w, h = im.size
    vig = Image.radial_gradient("L").resize((w, h)).point(lambda v: int(255 - 0.16 * v))
    return ImageChops.multiply(im, Image.merge("RGB", (vig, vig, vig)))


def faces(im):
    """Face boxes as fractions of the image: [(x0, y0, x1, y1), ...]"""
    g = np.asarray(im.convert("L").resize((900, int(900 * im.height / im.width))))
    out = []
    for c in CASC:
        for (x, y, w, h) in c.detectMultiScale(g, 1.1, 6, minSize=(int(g.shape[1] * 0.045),) * 2):
            b = (x / g.shape[1], y / g.shape[0], (x + w) / g.shape[1], (y + h) / g.shape[0])
            if not any(abs(b[0] - o[0]) < 0.05 and abs(b[1] - o[1]) < 0.05 for o in out):
                out.append(b)
    return out


def compose(path, look="film"):
    """Return (2560x1440 image filled edge to edge, note). Crop is centred on faces when there are any."""
    im = looks(ImageOps.exif_transpose(Image.open(path)).convert("RGB"), look)
    f = min(1.0, (im.width * 9 / 16) / im.height)           # fraction of the height that survives a 16:9 crop
    fc = faces(im) if f < 0.999 else []
    note = ""
    if fc:
        top, bot = min(b[1] for b in fc), max(b[3] for b in fc)
        lo = min(1 - f, max(0.0, top - 0.06))                # headroom above the highest face
        if bot > lo + f - 0.01:                              # bodies don't fit: centre between top and bottom of the faces
            lo = min(1 - f, max(0.0, (top + bot) / 2 - f / 2))
        if top < lo + 0.005 or bot > lo + f - 0.005:
            note = "face cut"
        cen = lo / (1 - f) if f < 1 else 0.5
    else:
        cen = 0.38
    return ImageOps.fit(im, (2560, 1440), Image.LANCZOS, centering=(0.5, cen)), note


def build(folder, s):
    work, out = (os.path.join(folder, d) for d in ("work", "clips"))
    for d in (work, out, os.path.join(folder, "thumbs")):
        os.makedirs(d, exist_ok=True)
    pid = s["id"]
    comp, note = compose(os.path.join(folder, s["src"]))
    comp.save(os.path.join(work, pid + "-p720.png"))
    anim.caption(s).save(os.path.join(work, pid + "-c720.png"))
    th = comp.copy(); th.thumbnail((560, 315), Image.LANCZOS); th.save(os.path.join(folder, "thumbs", pid + ".jpg"), quality=72, optimize=True)
    n = FPS * SECS
    z = f"1+0.10*on/{n}" if int(pid) % 2 else f"1.10-0.10*on/{n}"
    vf = (f"[0:v]scale=5120:2880:flags=lanczos,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={FPS}[p];"
          f"[p][1:v]overlay=0:0,fade=t=in:st=0:d=1,fade=t=out:st={SECS-1}:d=1,format=yuv420p")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", os.path.join(work, pid + "-p720.png"),
                    "-loop", "1", "-i", os.path.join(work, pid + "-c720.png"), "-filter_complex", vf, "-t", str(SECS), "-r", str(FPS),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-profile:v", "high", "-level", "4.0",
                    "-movflags", "+faststart", "-an", os.path.join(out, pid + ".mp4")], check=True)
    if not os.environ.get("NO_FILLCHECK"):                   # parallel builds must not race on this file
        m = os.path.join(folder, "fillcheck.json")
        d = json.load(open(m)) if os.path.exists(m) else {}
        d[pid] = {"layout": "fill", "note": note}
        json.dump(d, open(m, "w"), indent=1)
    print("built", folder, pid, note, flush=True)


if __name__ == "__main__":
    folder, ids = sys.argv[1], sys.argv[2:]
    meta = json.load(open(os.path.join(folder, "trip.json")))
    region = meta.get("region", "")
    import functools
    compose = functools.partial(compose, look=meta.get("look", "film"))
    for s in json.load(open(os.path.join(folder, "slides.json"))):
        if region: s.setdefault("region", region)
        if ids and s["id"] not in ids:
            continue
        if not ids and os.path.exists(os.path.join(folder, "clips", s["id"] + ".mp4")):
            continue
        build(folder, s)
