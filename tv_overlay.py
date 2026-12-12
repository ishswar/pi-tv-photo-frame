#!/usr/bin/env python3
"""TV overlay for the photo frame: date + time top-right, stacked, "Fri Dec 11" over "7:05 PM";
a title card when an album is switched, and, while the phone's album list is open, a full-screen album grid (see grid_image).

Uses mpv's own on-screen text (show-text) through the frame socket, styled top-right with mpv's
OSD options. (The styled ASS overlay does not draw on this Pi's mpv build, so it is not used.)
The text is re-sent every 20 s and lasts 45 s, so it also comes back if mpv restarts.
The colour follows the photo: ~/trips/<trip>/clock.json (from clock_colors.py) holds how bright the
top-right corner of each clip is; bright corners get dark text, dark corners get white text.
While the phone's album list is open, remote.py writes /tmp/menu.json; this script then draws a full-screen
4 x 3 grid (cover, name, photo count; the phone's highlight in gold) as an mpv overlay-add image, scrolling with the phone.
Started from ~/.config/labwc/autostart. Needs python3-pil and numpy (both on the Pi).
"""
import json, os, socket, time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SOCK = "/tmp/frame.sock"
SHOW_MS = 45000
REFRESH_S = 20
LIGHT, DARK = "#FFFFFF", "#111111"
THRESHOLD = 0.25      # corner brightness above this gets dark text (0.18 is the even-contrast point)
CURRENT = "/home/pi/trips/current"
# mpv lays the OSD out on a 720p grid and scales it to the screen, so 31 is about 47 px on 1080p
OSD = {
    "osd-align-x": "right",
    "osd-align-y": "top",
    "osd-margin-x": 40,
    "osd-margin-y": 28,
    "osd-font": os.environ.get("FRAME_OSD_FONT", "serif"),
    "osd-font-size": 31,
    "osd-bold": True,
    "osd-border-size": 0,                 # no outline
    "osd-shadow-offset": 0,               # no shadow, no outline
    "osd-blur": 0,
    "osd-border-style": "outline-and-shadow",
}
MENU_FILE = "/tmp/menu.json"
MENU_LIVE_S = 25          # the phone refreshes every 8 s; no news for 25 s means it closed or lost signal
GRID_FILE = "/tmp/grid.bgra"


def text_now() -> str:
    # two stacked lines, the time a little larger (sizes are scaled from the base font size): "Fri Dec 11" over "7:05 PM"
    # (%-I drops the leading zero). The ${osd-ass-cc} markers let mpv accept the size codes.
    date = time.strftime("%a %b %-d")
    clock = time.strftime("%-I:%M %p")
    return "{\\fscx82\\fscy82}" + date + "\\N{\\fscx125\\fscy125}" + clock


def menu_state():
    """The phone's open album list, or None."""
    try:
        m = json.load(open(MENU_FILE))
        if time.time() - m["ts"] < MENU_LIVE_S and m["items"] and all(isinstance(i, dict) and "id" in i for i in m["items"]):
            return m
    except (OSError, ValueError, KeyError):
        pass
    return None


# ---- full-screen album grid (drawn as an mpv image overlay) ----
COLS, ROWS = 4, 3
_HOME_FONT = os.path.expanduser("~/.local/share/fonts/Baskerville.ttc")
# Set FRAME_FONT to any serif .ttf/.ttc (copy it to the Pi). Falls back to Baskerville if you installed it, DejaVu Serif (ships with Raspberry Pi OS Desktop), then Pillow's default.
FONT = next((p for p in (os.environ.get("FRAME_FONT", ""), _HOME_FONT, "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf") if p and os.path.exists(p)), None)
BG, GOLD_RGB, CREAM, DIM = (15, 14, 12), (220, 181, 107), (241, 233, 216), (163, 154, 136)
_thumbs, _fonts = {}, {}


def font(size, idx=0):
    if (size, idx) not in _fonts:
        if not FONT:
            _fonts[(size, idx)] = ImageFont.load_default(size)
        else:
            try:
                _fonts[(size, idx)] = ImageFont.truetype(FONT, size, index=idx)
            except OSError:
                _fonts[(size, idx)] = ImageFont.truetype(FONT, size)   # plain .ttf has no collection index
    return _fonts[(size, idx)]


def fit(text, f, width):
    """Shorten text with an ellipsis until it fits in width pixels."""
    while len(text) > 1 and f.getlength(text) > width:
        text = text[:-2].rstrip() + "\u2026"
    return text


def cover(item, w, h):
    """The album's cover photo, cropped to w x h."""
    key = (item["id"], w, h)
    if key not in _thumbs:
        try:
            im = Image.open("/home/pi/trips/%s/thumbs/%s.jpg" % (item["id"], item["cover"])).convert("RGB")
            sc = max(w / im.width, h / im.height)
            im = im.resize((round(im.width * sc), round(im.height * sc)), Image.BILINEAR)
            x, y = (im.width - w) // 2, (im.height - h) // 2
            _thumbs[key] = im.crop((x, y, x + w, y + h))
        except OSError:
            _thumbs[key] = Image.new("RGB", (w, h), (40, 36, 30))
    return _thumbs[key]


def card(it, w, h, r):
    """One album card: rounded cover photo with the name and photo count on a dark fade at the bottom."""
    meta = " \u00b7 ".join(t for t in ("%s photos" % it["count"], it.get("subtitle")) if t)
    key = (it["id"], it["name"], meta, w, h)
    if key not in _thumbs:
        im = cover(it, w, h).convert("RGBA")
        fade = Image.new("L", (1, h))
        fade.putdata([int(235 * min(1.0, max(0.0, (y / h - 0.45) / 0.55)) ** 1.3) for y in range(h)])
        im.alpha_composite(Image.merge("RGBA", (Image.new("L", (w, h), 0),) * 3 + (fade.resize((w, h)),)))
        d = ImageDraw.Draw(im)
        pad = round(r * 0.8)
        f1, f2 = font(round(h * 0.125), 1), font(round(h * 0.085), 2)
        d.text((pad, h - pad - f2.size * 1.35 - f1.size * 1.05), fit(it["name"], f1, w - 2 * pad), font=f1, fill=CREAM)
        d.text((pad, h - pad - f2.size * 1.15), fit(meta, f2, w - 2 * pad), font=f2, fill=(205, 196, 176))
        mask = Image.new("L", (w * 2, h * 2), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), r * 2, fill=255)
        im.putalpha(mask.resize((w, h), Image.LANCZOS))
        _thumbs[key] = im
    return _thumbs[key]


def grid_image(m, W, H):
    """Album picker: 4 x 3 rounded cards (cover, name and photo count on the photo) with the phone's highlight in gold."""
    k = W / 1280.0                                   # layout is designed on 1280 x 720
    S = lambda v: round(v * k)
    items, ids = m["items"], [i["id"] for i in m["items"]]
    n = len(items)
    hi = ids.index(m["hi"]) if m["hi"] in ids else 0
    rows = (n + COLS - 1) // COLS
    top = max(0, min(hi // COLS - 1, rows - ROWS))
    img = Image.new("RGBA", (W, H), BG + (255,))
    d = ImageDraw.Draw(img)
    d.text((S(60), S(24)), "Choose an album", font=font(S(32), 1), fill=CREAM)
    d.text((W - S(60), S(32)), "%d of %d" % (hi + 1, n), font=font(S(22)), fill=DIM, anchor="ra")
    cw, ch, gap, x0, y0, pitch, rad = S(272), S(172), S(24), S(60), S(84), S(204), S(16)
    for r in range(ROWS):
        for c in range(COLS):
            idx = (top + r) * COLS + c
            if idx >= n:
                continue
            it = items[idx]
            x, y = x0 + c * (cw + gap), y0 + r * pitch
            if idx == hi:
                b = S(9) if m.get("chosen") else S(5)
                d.rounded_rectangle((x - b, y - b, x + cw + b - 1, y + ch + b - 1), rad + b, fill=GOLD_RGB)
            img.alpha_composite(card(it, cw, ch, rad), (x, y))
            if idx == hi and m.get("chosen"):         # the album picked on the phone: "Opening..." across the card
                f = font(S(26), 1)
                tw = f.getlength("Opening\u2026")
                cx, cy = x + cw // 2, y + ch // 2
                d.rounded_rectangle((cx - tw / 2 - S(22), cy - S(26), cx + tw / 2 + S(22), cy + S(26)), S(26), fill=(15, 14, 12, 225))
                d.text((cx, cy), "Opening\u2026", font=f, fill=GOLD_RGB, anchor="mm")
            elif it["id"] == m["cur"]:                # "playing" pill, top-right of the card
                f = font(S(14), 2)
                tw = f.getlength("playing")
                px, py = x + cw - S(10) - tw - S(16), y + S(10)
                d.rounded_rectangle((px, py, px + tw + S(16), py + S(24)), S(12), fill=(15, 14, 12, 215))
                d.text((px + S(8), py + S(3)), "playing", font=f, fill=GOLD_RGB)
    if rows > ROWS:                                   # scrollbar
        bx, bh = W - S(30), H - S(120)
        d.rounded_rectangle((bx, S(84), bx + S(4), S(84) + bh), S(2), fill=(48, 42, 34))
        th = bh * ROWS / rows
        ty = S(84) + (bh - th) * (top / (rows - ROWS))
        d.rounded_rectangle((bx, ty, bx + S(4), ty + th), S(2), fill=GOLD_RGB)
    return img.convert("RGB")


def show_grid(m) -> bool:
    r = ipc([["get_property", "osd-width"], ["get_property", "osd-height"]])
    if not r or r[0].get("error") != "success":
        return False
    W, H = r[0]["data"], r[1]["data"]
    a = np.asarray(grid_image(m, W, H))
    bgra = np.dstack([a[:, :, 2], a[:, :, 1], a[:, :, 0], np.full(a.shape[:2], 255, np.uint8)])
    with open(GRID_FILE + ".new", "wb") as f:
        f.write(bgra.tobytes())
    os.replace(GRID_FILE + ".new", GRID_FILE)
    r = ipc([["show-text", "", 1], ["overlay-add", 2, 0, 0, GRID_FILE, 0, "bgra", W, H, W * 4]])
    return bool(r) and r[-1].get("error") == "success"


TITLE_FILE, TITLE_S = "/tmp/title.json", 2.3
_last_title = [0.0]
_title_ready = {"key": None}


def bgra_file(path, img):
    """Write a PIL image as opaque raw BGRA for mpv's overlay-add."""
    a = np.asarray(img.convert("RGB"))
    with open(path, "wb") as fh:
        fh.write(np.dstack([a[:, :, 2], a[:, :, 1], a[:, :, 0], np.full(a.shape[:2], 255, np.uint8)]).tobytes())


def osd_size():
    r = ipc([["get_property", "osd-width"], ["get_property", "osd-height"]])
    return (r[0]["data"], r[1]["data"]) if r and r[0].get("error") == "success" else (0, 0)


def prepare_title(info) -> None:
    """Title card pieces, rendered ahead of time (slow on the Pi): a black screen with the album name, the line in
    LINE_STEPS growing steps, and the date. The date sits right under the line. Done as soon as an album is picked."""
    W, H = osd_size()
    key = (info["name"], info.get("sub", ""), W, H)
    if not W or _title_ready["key"] == key:
        return
    k = W / 1280.0
    size = round(112 * k)
    f = font(size, 1)
    while f.getlength(info["name"]) > W * 0.84 and size > 30:
        size -= 4
        f = font(size, 1)
    cy = round(H * 0.44)
    img = Image.new("RGB", (W, H), (0, 0, 0))
    ImageDraw.Draw(img).text((W / 2, cy), info["name"], font=f, fill=CREAM, anchor="mm")
    bgra_file("/tmp/title-bg.bgra", img)
    lw, lh = round(260 * k), max(3, round(4 * k))                 # the line: grows from the centre to 260 px wide
    ly = cy + round(size * 0.68)
    for i in range(1, LINE_STEPS + 1):
        box = Image.new("RGB", (lw, lh), (0, 0, 0))
        w = round(lw * i / LINE_STEPS)
        ImageDraw.Draw(box).rectangle(((lw - w) // 2, 0, (lw + w) // 2, lh), fill=GOLD_RGB)
        bgra_file("/tmp/title-line%d.bgra" % i, box)
    sub = " ".join(info.get("sub", "").upper())
    dh = round(48 * k)
    dbox = Image.new("RGB", (W, dh), (0, 0, 0))
    ImageDraw.Draw(dbox).text((W / 2, dh / 2), sub, font=font(round(26 * k), 0), fill=GOLD_RGB, anchor="mm")
    bgra_file("/tmp/title-date.bgra", dbox)
    _title_ready.update(key=key, W=W, H=H, lw=lw, lh=lh, lx=(W - lw) // 2, ly=ly, dy=ly + lh + round(18 * k), dh=dh)


LINE_STEPS = 8


def show_title(info, drop_grid=False) -> None:
    """Black screen, the name, a gold line that draws itself, the date right under it, a short hold; then the album's
    first photo starts from its beginning (it fades in from black by itself)."""
    time.sleep(0.3)                                         # let the album switch finish first
    prepare_title(info)
    t = _title_ready
    if not t.get("W"):
        return
    W, H = t["W"], t["H"]
    ipc([["show-text", "", 1], ["overlay-add", 3, 0, 0, "/tmp/title-bg.bgra", 0, "bgra", W, H, W * 4],
         ["set_property", "pause", True]])
    if drop_grid:
        hide_grid()                                         # the black card is on top, so no flash of the photo
    time.sleep(0.25)
    for i in range(1, LINE_STEPS + 1):
        ipc([["overlay-add", 4, t["lx"], t["ly"], "/tmp/title-line%d.bgra" % i, 0, "bgra", t["lw"], t["lh"], t["lw"] * 4]])
        time.sleep(0.07)
    ipc([["overlay-add", 5, 0, t["dy"], "/tmp/title-date.bgra", 0, "bgra", W, t["dh"], W * 4]])
    time.sleep(TITLE_S)
    ipc([["seek", 0, "absolute"], ["overlay-remove", 3], ["overlay-remove", 4], ["overlay-remove", 5],
         ["set_property", "pause", False]])


def new_title():
    """A title card the phone asked for (album switched) in the last few seconds, not shown yet."""
    try:
        t = json.load(open(TITLE_FILE))
        if t["ts"] > _last_title[0] and time.time() - t["ts"] < 6:
            _last_title[0] = t["ts"]
            return t
    except (OSError, ValueError, KeyError):
        pass
    return None


def hide_grid():
    ipc([["overlay-remove", 2]])


_cache = {"key": None, "data": {}}


def brightness_table() -> dict:
    """clock.json of the trip that is playing (re-read when the file or the trip changes)."""
    path = os.path.join(os.path.realpath(CURRENT), "clock.json")
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        return {}
    if key != _cache["key"]:
        try:
            _cache["data"], _cache["key"] = json.load(open(path)), key
        except (OSError, ValueError):
            _cache["data"], _cache["key"] = {}, key
    return _cache["data"]


def ipc(cmds):
    """Run mpv commands on the frame socket; returns the list of replies, or None if mpv is not there."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.connect(SOCK)
            f = s.makefile("rwb")
            replies = []
            for i, c in enumerate(cmds):
                f.write((json.dumps({"command": c, "request_id": i + 1}) + "\n").encode())
                f.flush()
                while True:                       # skip event lines, wait for our reply
                    line = f.readline()
                    if not line:
                        return None
                    r = json.loads(line)
                    if r.get("request_id") == i + 1:
                        replies.append(r)
                        break
            return replies
    except (OSError, ValueError):
        return None


def colour_now() -> str:
    """White or dark, whichever reads better on the corner of the photo that is on screen."""
    r = ipc([["get_property", "filename"]])
    name = (r[0].get("data") if r and r[0].get("error") == "success" else "") or ""
    luma = brightness_table().get(os.path.splitext(name)[0])
    return DARK if luma is not None and luma > THRESHOLD else LIGHT


def send(text: str, colour: str) -> bool:
    cmds = [["set_property", k, v] for k, v in OSD.items()]
    cmds.append(["set_property", "osd-color", colour])
    cmds.append(["expand-properties", "show-text", "${osd-ass-cc/0}" + text + "${osd-ass-cc/1}", SHOW_MS])  # expands the ${osd-ass-cc} markers
    r = ipc(cmds)
    return bool(r) and all(x.get("error") == "success" for x in r)


def main() -> None:
    last_sent, last_key, grid_key = 0.0, None, None
    while True:
        m = menu_state()
        if m:                                     # album picker open on the phone: take over the screen
            gk = (m["hi"], m["cur"], bool(m.get("chosen")), tuple(i["id"] for i in m["items"]))
            if gk != grid_key and show_grid(m):
                grid_key = gk
                if m.get("chosen"):                   # get the title card ready while the phone's tap is shown
                    it = next((i for i in m["items"] if i["id"] == m["hi"]), None)
                    if it:
                        prepare_title({"name": it["name"], "sub": it.get("subtitle", "")})
        else:
            t = new_title()
            if t:                                 # album switched: black title card first (it also covers the grid)
                show_title(t, drop_grid=grid_key is not None)
                grid_key, last_key = None, None
            elif grid_key is not None:            # picker closed without switching: drop the overlay, clock back
                hide_grid()
                grid_key, last_key = None, None
            key = (text_now(), colour_now())
            if key != last_key or time.time() - last_sent >= REFRESH_S:
                if send(*key):
                    last_sent, last_key = time.time(), key
                else:                              # mpv not up yet: try again in 3 s
                    last_sent, last_key = time.time() - REFRESH_S + 3, None
        time.sleep(0.4 if m else 0.5)


if __name__ == "__main__":
    main()
