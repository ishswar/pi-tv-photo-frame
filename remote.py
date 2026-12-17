#!/usr/bin/python3
"""Phone remote for the photo frame. Runs on the Pi, home network only (never exposed to the internet).

Open https://<your-name> (for example a DNS name that points to the Pi's private home address, so it works only on your home Wi-Fi); a PIN is asked once, then a 90-day cookie remembers the phone.
PIN settings live in ~/remote.conf (mode 600): {"salt": ..., "pin_hash": ..., "secret": ...}
Set a new PIN:  python3 ~/remote.py --set-pin <your-PIN>
Test mode (no login): REMOTE_DEV=1
"""
import re, subprocess, threading, urllib.request, hashlib, hmac, json, os, secrets, socket, ssl, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CERT = os.path.join(os.path.expanduser("~"), "certs", "fullchain.pem")
KEY = os.path.join(os.path.expanduser("~"), "certs", "privkey.pem")
TLS = os.path.exists(CERT) and os.path.exists(KEY)
PORT = 443 if TLS else 8490
HOME = os.path.expanduser("~")
CONF = os.path.join(HOME, "remote.conf")
DEV = os.environ.get("REMOTE_DEV") == "1"
TRIPS_DIR = os.path.join(HOME, "trips")
_cache = {}


def trip_dir(tid):
    if not tid or not tid.replace("-", "").replace("_", "").isalnum():
        return None
    d = os.path.join(TRIPS_DIR, tid)
    return d if os.path.isfile(os.path.join(d, "trip.json")) else None


def load_trip(tid):
    """trip.json plus its slides, cached until the files change."""
    d = trip_dir(tid)
    if not d:
        return None
    key = (tid, os.path.getmtime(os.path.join(d, "trip.json")), os.path.getmtime(os.path.join(d, "slides.json")))
    if _cache.get(tid, (None,))[0] != key:
        t = json.load(open(os.path.join(d, "trip.json")))
        sl = {x["id"]: x for x in json.load(open(os.path.join(d, "slides.json")))}
        _cache[tid] = (key, dict(t, id=tid, count=len(sl), slides=sl))
    return _cache[tid][1]


def all_trips():
    out = []
    try:
        names = sorted(os.listdir(TRIPS_DIR))
    except OSError:
        return out
    for n in names:
        if n.startswith(".") or os.path.islink(os.path.join(TRIPS_DIR, n)):
            continue
        try:
            t = load_trip(n)
        except (OSError, ValueError, KeyError):
            t = None
        if t:
            out.append({k: t.get(k, "") for k in ("id", "name", "subtitle", "cover", "count")})
    return out


STATE = os.path.join(TRIPS_DIR, "state.json")


def state():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {}


def save_state(st):
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w"))
    os.replace(tmp, STATE)


def current_trip():
    st = state()
    if trip_dir(st.get("trip")):
        return st["trip"]
    try:
        return os.path.basename(os.path.realpath(os.path.join(TRIPS_DIR, "current")))
    except OSError:
        return ""


def trip_mode(tid):
    m = state().get("modes", {}).get(tid) or {}
    return (m.get("mode") if m.get("mode") in ("random", "timeline", "group") else "random"), m.get("value", "")


def groups_of(t):
    g = {}
    for x in t["slides"].values():
        g.setdefault(x.get("place", ""), []).append(x.get("ts", ""))
    return sorted(({"name": k, "count": len(v), "first": min(v)} for k, v in g.items() if k), key=lambda z: z["first"])


def order(t, mode, value):
    import random
    sl = list(t["slides"].values())
    if mode == "group":
        names = [g["name"] for g in groups_of(t)]
        if value in names:
            names = [value]
        out = []
        for n in names:
            out += sorted((x for x in sl if x.get("place") == n), key=lambda x: (x.get("ts", ""), x["id"]))
        return out
    if mode == "timeline":
        return sorted(sl, key=lambda x: (x.get("ts", ""), x["id"]))
    random.shuffle(sl)
    return sl


def display_mode(tid):
    t = load_trip(tid) or {}
    return t.get("display", "1280x720@60")


def set_display(tid):
    """Switch the TV output (720p for most trips, 1080p for trips built at 1080p), only if it differs."""
    import subprocess
    env = dict(os.environ, XDG_RUNTIME_DIR="/run/user/1000", WAYLAND_DISPLAY="wayland-0")
    try:
        cur = subprocess.run(["wlr-randr"], env=env, timeout=10, capture_output=True, text=True).stdout
        if any(l.strip().startswith(display_mode(tid).split("@")[0] + " px") and "current" in l for l in cur.splitlines()):
            return
        subprocess.run(["wlr-randr", "--output", "HDMI-A-1", "--mode", display_mode(tid)], env=env, timeout=15, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass


def write_playlist(tid, mode, value, resume=None):
    d = trip_dir(tid)
    t = load_trip(tid)
    cd = t.get("clips_dir", "clips")
    items = [x for x in order(t, mode, value) if os.path.exists(os.path.join(d, cd, x["id"] + ".mp4"))]
    ids = [x["id"] for x in items]
    if resume in ids and mode != "random" and ids.index(resume) < len(ids) - 1:     # continue where this album stopped
        k = ids.index(resume)
        items = items[k:] + items[:k]
    plist = os.path.join(d, "playlist.m3u")
    open(plist, "w").write("\n".join(os.path.join(d, cd, x["id"] + ".mp4") for x in items) + "\n")
    link, tmp = os.path.join(TRIPS_DIR, "current"), os.path.join(TRIPS_DIR, ".current.new")
    try:
        os.remove(tmp)
    except OSError:
        pass
    os.symlink(tid, tmp)
    os.replace(tmp, link)
    return plist, len(items)


MENU_FILE = "/tmp/menu.json"   # read by tv_overlay.py, which draws the album list on the TV


def write_menu(m):
    """Show (dict) or hide (None) the album list on the TV. The phone refreshes it every 8 s while open."""
    try:
        if m is None:
            os.remove(MENU_FILE)
        else:
            tmp = MENU_FILE + ".new"
            json.dump(m, open(tmp, "w"))
            os.replace(tmp, MENU_FILE)
    except OSError:
        pass


def play(tid, mode=None, value=None):
    """Choose a trip and how to play it, remember the choice, and restart the slideshow."""
    if not trip_dir(tid):
        return False
    m0, v0 = trip_mode(tid)
    mode = mode or m0
    value = v0 if value is None else value
    if mode not in ("random", "timeline", "group"):
        return False
    st = state()
    old = current_trip()
    switching = tid != old
    if switching:                                   # remember which photo the album we are leaving was on
        fn = mpv("/tmp/frame.sock", "get_property", "filename")
        if isinstance(fn, str) and old:
            st.setdefault("last", {})[old] = os.path.splitext(fn)[0]
    resume = st.get("last", {}).get(tid) if switching else None
    plist, n = write_playlist(tid, mode, value, resume)
    if not n:
        return False
    write_menu(None)
    if switching:                                   # a title card on the TV for the new album (tv_overlay.py)
        t = load_trip(tid) or {}
        try:
            json.dump({"name": t.get("name", tid), "sub": t.get("subtitle", ""), "ts": time.time()}, open("/tmp/title.json", "w"))
        except OSError:
            pass
    st["trip"] = tid
    st.setdefault("modes", {})[tid] = {"mode": mode, "value": value}
    save_state(st)
    mpv("/tmp/frame.sock", "set_property", "shuffle", False)
    set_display(tid)
    mpv("/tmp/frame.sock", "loadlist", plist, "replace")
    mpv("/tmp/frame.sock", "set_property", "pause", False)
    return True


def conf():
    try:
        return json.load(open(CONF))
    except (OSError, ValueError):
        return None


def mpv(sock, *cmd):
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(2)
    try:
        s.connect(sock)
        s.sendall((json.dumps({"command": list(cmd)}) + "\n").encode())
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(4096)
            if not chunk:
                break
            data += chunk
        for line in data.decode().splitlines():
            msg = json.loads(line)
            if "error" in msg:
                return msg.get("data")
    except (OSError, ValueError):
        return None
    finally:
        s.close()


SCHED = os.path.join(HOME, "schedule.json")      # {"enabled": bool, "off": "23:30", "on": "08:00"}
TV = {"state": "unknown", "at": 0.0}
FIRED = {}


def schedule():
    d = {"enabled": False, "off": "23:30", "on": "08:00"}   # off until you create ~/schedule.json (needs HDMI-CEC)
    try:
        d.update(json.load(open(SCHED)))
    except (OSError, ValueError):
        pass
    return d


def save_schedule(body):
    import re
    d = schedule()
    for k in ("off", "on"):
        if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(body.get(k, ""))):
            d[k] = body[k]
    if "enabled" in body:
        d["enabled"] = bool(body["enabled"])
    json.dump(d, open(SCHED, "w"))
    return d


def tv_state():
    """standby | on | to-on | unknown (HDMI-CEC power state of the TV, cached 15 s)."""
    if time.time() - TV["at"] > 15:
        try:
            out = subprocess.run(["cec-ctl", "-d", "/dev/cec0", "--to", "0", "--give-device-power-status"], capture_output=True, text=True, timeout=6).stdout
            m = re.search(r"pwr-state: (\S+)", out)
            TV.update(state=m.group(1) if m else "unknown", at=time.time())
        except Exception:
            TV.update(state="unknown", at=time.time())
    return TV["state"]


def tv_power(which):
    subprocess.Popen(["/home/pi/tv-power.sh", which], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    TV.update(state="standby" if which == "off" else "to-on", at=time.time())


def scheduler():
    """Every 20 s: at the set times put the TV to sleep / wake it (once per day each)."""
    while True:
        try:
            sc, now = schedule(), time.strftime("%H:%M")
            if sc["enabled"]:
                for which in ("off", "on"):
                    key = (which, time.strftime("%Y-%m-%d"))
                    if now == sc[which] and key not in FIRED:
                        FIRED.clear(); FIRED[key] = True
                        tv_power(which)
        except Exception:
            pass
        time.sleep(20)


def status():
    track = mpv("/tmp/music.sock", "get_property", "filename") or ""
    clip = (mpv("/tmp/frame.sock", "get_property", "filename") or "").replace(".mp4", "")
    tid = current_trip()
    t = load_trip(tid) or {"slides": {}}
    s = t["slides"].get(clip, {})
    vol = mpv("/tmp/music.sock", "get_property", "volume")
    return {
        "music": track.rsplit(".", 1)[0].replace("-", " ")[:60] if track else "not running",
        "muted": bool(mpv("/tmp/music.sock", "get_property", "mute")),
        "music_paused": bool(mpv("/tmp/music.sock", "get_property", "pause")),
        "volume": int(vol) if vol is not None else None,
        "photo": (s.get("name", "") + (" · " + s["place"] if s.get("place") else "")) if s else ("not running" if not clip else clip),
        "photo_id": clip if s else "", "trip": tid, "trip_name": t.get("name", ""), "trip_subtitle": t.get("subtitle", ""),
        "trip_count": t.get("count", 0), "trips": all_trips(),
        "mode": trip_mode(tid)[0], "value": trip_mode(tid)[1], "groups": groups_of(t) if t.get("slides") else [],
        "group_label": t.get("group_label", "By place"), "group_all": t.get("group_all", "All places"), "group_hint": t.get("group_hint", "One place at a time, in the order you visited."),
        "photo_name": s.get("name", ""), "photo_place": s.get("place", ""), "photo_date": s.get("date", ""), "photo_fact": s.get("fact", ""),
        "photo_paused": bool(mpv("/tmp/frame.sock", "get_property", "pause")),
        "tv": tv_state(), "schedule": schedule(),
    }


MUSIC_STATE = os.path.join(HOME, "music-state.json")   # {"mute": bool, "volume": int}; read by pi/music-player.sh at start


def save_music():
    """Remember mute and volume so a restart comes back the way it was left."""
    vol = mpv("/tmp/music.sock", "get_property", "volume")
    mute = mpv("/tmp/music.sock", "get_property", "mute")
    if vol is None or mute is None:
        return
    tmp = MUSIC_STATE + ".tmp"
    json.dump({"mute": bool(mute), "volume": int(vol)}, open(tmp, "w"))
    os.replace(tmp, MUSIC_STATE)


def act(name):
    M, F = "/tmp/music.sock", "/tmp/frame.sock"
    if name == "mute": mpv(M, "set_property", "mute", True)
    elif name == "unmute": mpv(M, "set_property", "mute", False)
    elif name == "music_next": mpv(M, "playlist-next", "force")
    elif name == "music_toggle": mpv(M, "cycle", "pause")
    elif name == "vol_up": mpv(M, "add", "volume", 8)
    elif name == "vol_down": mpv(M, "add", "volume", -8)
    elif name == "photo_next": mpv(F, "playlist-next", "force")
    elif name == "photo_prev": mpv(F, "playlist-prev", "force")
    elif name == "photo_toggle": mpv(F, "cycle", "pause")
    elif name == "tv_off": tv_power("off")
    elif name == "tv_on": tv_power("on")
    elif name == "clear_popups":
        # a stuck Wi-Fi / low-voltage pop-up belongs to the desktop panel; lwrespawn starts it again at once
        subprocess.Popen(["pkill", "-x", "wf-panel-pi"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif name == "pi_restart":
        subprocess.Popen(["sh", "-c", "sleep 2; sudo -n systemctl reboot"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    else: return False
    if name in ("mute", "unmute", "vol_up", "vol_down"): save_music()
    return True


FAILS = {}      # ip -> [timestamps of wrong PINs]
COOKIE = "frame_session"


def pin_hash(salt, pin):
    return hashlib.sha256((salt + ":" + pin).encode()).hexdigest()


def sign(secret, expiry):
    return "%d.%s" % (expiry, hmac.new(secret.encode(), str(expiry).encode(), hashlib.sha256).hexdigest())


def authorized(headers):
    if DEV:
        return True
    c = conf()
    if not c:
        return False
    for part in headers.get("Cookie", "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE and "." in v:
            exp, _, _ = v.partition(".")
            try:
                if int(exp) > time.time() and hmac.compare_digest(v, sign(c["secret"], int(exp))):
                    return True
            except ValueError:
                pass
    return False


def blocked(ip):
    now = time.time()
    FAILS[ip] = [t for t in FAILS.get(ip, []) if now - t < 300]
    return len(FAILS[ip]) >= 5


TG_CONF = os.path.join(HOME, "telegram.conf")      # {"token": ..., "chat_id": ...} mode 600 (optional: forgot-PIN codes are sent to your Telegram)
RESET = {"code": None, "expires": 0.0, "tries": 0, "sent": []}
RESET_TTL, RESET_TRIES, RESET_PER_HOUR = 600, 3, 3


def tg_send(text):
    c = json.load(open(TG_CONF))
    req = urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % c["token"],
                                 data=json.dumps({"chat_id": c["chat_id"], "text": text}).encode(), headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=15).read()


def reset_send():
    """New 6-digit one-time code to Telegram. Returns a message for the page."""
    now = time.time()
    RESET["sent"] = [t for t in RESET["sent"] if now - t < 3600]
    if len(RESET["sent"]) >= RESET_PER_HOUR:
        return "Too many codes this hour. Try again later."
    code = "%06d" % secrets.randbelow(10 ** 6)
    try:
        tg_send("SamsungPi code: %s (valid 10 minutes). If you did not ask for this, ignore it." % code)
    except Exception:
        return "Could not reach Telegram. Try again."
    RESET.update(code=code, expires=now + RESET_TTL, tries=0)
    RESET["sent"].append(now)
    return "Code sent to your Telegram."


def reset_check(entered):
    if not RESET["code"]:
        return False
    if time.time() > RESET["expires"] or RESET["tries"] >= RESET_TRIES:
        RESET["code"] = None
        return False
    RESET["tries"] += 1
    ok = hmac.compare_digest("".join(ch for ch in entered if ch.isdigit()).zfill(6), RESET["code"])
    if ok or RESET["tries"] >= RESET_TRIES:
        RESET["code"] = None
    return ok


LOGIN = """<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>SamsungPi</title>
<style>:root{color-scheme:dark}body{margin:0;background:#0b0907;color:#f1e9dc;font-family:Georgia,serif;padding:40px 22px;max-width:420px;margin:auto;text-align:center}
input{width:100%;box-sizing:border-box;padding:16px;font-size:24px;letter-spacing:.3em;text-align:center;background:#171310;color:#f1e9dc;border:1px solid #4a3a28;border-radius:14px;margin:18px 0}
button{width:100%;padding:16px;font:inherit;font-size:18px;color:#f1e9dc;background:#6b4f2a;border:0;border-radius:14px}p{color:#d98a6a;min-height:20px}</style></head><body>
<h2 style="font-weight:400">SamsungPi</h2><form method=post action=/login><input name=pin type=password inputmode=numeric autocomplete=current-password placeholder=PIN autofocus>
<button>Open</button></form><p>{msg}</p>{extra}</body></html>"""
FORGOT = '<form method=post action=/forgot style="margin-top:6px"><button style="background:none;color:#a89880;font-size:15px;padding:8px;text-decoration:underline">Forgot PIN? Send a code to my Telegram</button></form>'
CODEFORM = '<form method=post action=/code><input name=code inputmode=numeric autocomplete=one-time-code placeholder="6-digit code"><button>Open with code</button></form>'


PAGE = """<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name=theme-color content="#0b0907">
<meta name=apple-mobile-web-app-capable content=yes><meta name=apple-mobile-web-app-title content="SamsungPi">
<meta name=apple-mobile-web-app-status-bar-style content=black-translucent><title>SamsungPi</title><style>
:root{color-scheme:dark;--gold:#d6be8c;--ink:#f3ebde;--mute:#a99c86;--card:#15110e;--line:#2a2219}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:radial-gradient(1200px 600px at 50% -10%,#241a10,#0b0907 60%);color:var(--ink);font-family:Georgia,'Times New Roman',serif;
padding:calc(18px + env(safe-area-inset-top)) 16px calc(28px + env(safe-area-inset-bottom));max-width:480px;margin:auto;min-height:100vh}
header{display:flex;align-items:baseline;justify-content:space-between;margin:2px 4px 14px}
h1{font-weight:400;font-size:24px;letter-spacing:.06em;margin:0}.sub{color:var(--mute);font-size:13px;letter-spacing:.14em;text-transform:uppercase}
.card{background:linear-gradient(180deg,#18130f,#120e0b);border:1px solid var(--line);border-radius:22px;padding:14px;margin:0 0 14px;box-shadow:0 10px 30px #0008}
.lab{display:flex;align-items:center;gap:8px;color:var(--gold);font-size:12px;letter-spacing:.18em;text-transform:uppercase;margin:2px 4px 10px}
.lab svg{width:16px;height:16px}
.pic{position:relative;border-radius:14px;overflow:hidden;aspect-ratio:16/9;background:#000}
.pic img{width:100%;height:100%;object-fit:cover;display:block;transition:opacity .4s}
.pic:after{content:"";position:absolute;inset:auto 0 0 0;height:60%;background:linear-gradient(transparent,#000c)}
.pic .t{position:absolute;left:14px;right:14px;bottom:10px;z-index:2}
.pic .n{font-size:22px;line-height:1.15;text-shadow:0 2px 8px #000}.pic .m{font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--gold);margin-top:3px}
.fact{color:#d9cfbd;font-style:italic;font-size:15px;line-height:1.4;margin:12px 4px 4px;min-height:42px}
.song{font-size:17px;margin:2px 4px 12px;line-height:1.3;min-height:22px}
.row{display:flex;gap:10px;margin-top:10px}
button{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;padding:14px 4px 10px;min-height:68px;
font:inherit;font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--ink);background:#211a13;border:1px solid #3a2e20;border-radius:16px;touch-action:manipulation}
button svg{width:26px;height:26px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
button:active{background:#4a3822;transform:scale(.97)}button.on{background:#6b4f2a;border-color:#9a7640}button.big{flex:1.4;background:#2c2216}
.vol{height:6px;border-radius:3px;background:#2a2219;margin:14px 4px 2px;overflow:hidden}.vol i{display:block;height:100%;background:linear-gradient(90deg,#8a6a38,var(--gold));width:0;transition:width .3s}
.trip{width:100%;flex:none;flex-direction:row;justify-content:flex-start;gap:14px;padding:10px 14px 10px 10px;margin:0 0 14px;min-height:0;text-align:left;text-transform:none;letter-spacing:0;font-size:16px;border-radius:20px}
.trip img,.ti img{width:64px;height:64px;border-radius:12px;object-fit:cover;flex:none;background:#000}
.tt{display:flex;flex-direction:column;gap:3px;flex:1;min-width:0}.tt b{font-weight:400;font-size:19px}.tt small,.ti small{color:var(--mute);font-size:13px}
.trip .chev{width:20px;height:20px;flex:none;color:var(--gold)}
.sheet{position:fixed;inset:0;background:#000b;display:none;align-items:flex-end;z-index:9}.sheet.open{display:flex}
.panel{width:100%;max-width:480px;margin:auto;background:#17120e;border:1px solid var(--line);border-radius:26px 26px 0 0;padding:10px 16px calc(24px + env(safe-area-inset-bottom));max-height:85vh;overflow-y:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch}
.grab{width:42px;height:4px;border-radius:2px;background:#4a3d2d;margin:2px auto 14px}
.ti{display:flex;align-items:center;gap:14px;width:100%;flex-direction:row;justify-content:flex-start;text-align:left;text-transform:none;letter-spacing:0;font-size:17px;padding:10px;margin:0 0 10px;min-height:0}
.ti .tt b{font-size:18px}.ti svg{width:22px;height:22px;color:var(--gold);flex:none}.more{color:var(--mute);font-size:13px;text-align:center;margin:6px 0 0}
.seg{display:flex;gap:8px}.seg button{min-height:62px;padding:10px 4px 8px}.seg button.on{background:#6b4f2a;border-color:#9a7640}
.hint{color:var(--mute);font-size:13px;margin:10px 4px 0;min-height:18px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 2px}.chips button{flex:none;flex-direction:row;min-height:0;padding:9px 13px;border-radius:999px;font-size:12px;letter-spacing:.04em;text-transform:none}
.chips button.on{background:#6b4f2a;border-color:#9a7640}.chips small{color:var(--mute);margin-left:6px}
.tm{display:flex;gap:10px;margin-top:12px}.tm label{flex:1;color:var(--mute);font-size:11px;letter-spacing:.14em;text-transform:uppercase;display:flex;flex-direction:column;gap:6px}
.tm input{font:inherit;font-size:20px;color:var(--ink);background:#211a13;border:1px solid #3a2e20;border-radius:14px;padding:10px;color-scheme:dark;width:100%}
.pill{display:inline-block;padding:3px 10px;border-radius:999px;font-size:12px;letter-spacing:.08em;background:#2a2219;color:var(--mute);margin-left:8px;text-transform:none}.pill.live{background:#3b2f17;color:var(--gold)}
.foot{text-align:center;color:#6f6454;font-size:12px;margin-top:6px}
</style></head><body>
<header><h1>SamsungPi</h1></header>
<button class=trip id=tripbtn onclick="sheet(true)"><img id=tc alt=""><span class=tt><b id=tn>…</b><small id=ts></small></span>
<svg viewBox="0 0 24 24" class=chev><polyline points="6 9 12 15 18 9"/></svg></button>
<div class=sheet id=sh onclick="if(event.target===this)sheet(false)"><div class=panel><div class=grab></div><div class=lab>Choose a trip</div><div id=tl></div>
<p class=more>More trips will show up here when you add another folder.</p></div></div>
<div class=card><div class=lab><svg viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=1.8 stroke-linecap=round stroke-linejoin=round><rect x=3 y=3 width=18 height=18 rx=2 /><circle cx=8.5 cy=8.5 r=1.5 /><polyline points="21 15 16 10 5 21" /></svg>On the TV now</div>
<div class=pic><img id=th alt=""><div class=t><div class=n id=pn>…</div><div class=m id=pm></div></div></div>
<div class=fact id=pf></div>
<div class=row>
<button onclick="go('photo_prev')"><svg viewBox="0 0 24 24"><polygon points="19 20 9 12 19 4 19 20"/><line x1=5 y1=19 x2=5 y2=5 /></svg>Back</button>
<button class=big id=pt onclick="go('photo_toggle')"><svg id=pti viewBox="0 0 24 24"></svg><span id=ptl>Pause</span></button>
<button onclick="go('photo_next')"><svg viewBox="0 0 24 24"><polygon points="5 4 15 12 5 20 5 4"/><line x1=19 y1=5 x2=19 y2=19 /></svg>Next</button></div></div>
<div class=card><div class=lab><svg viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=1.8 stroke-linecap=round stroke-linejoin=round><polyline points="16 3 21 3 21 8"/><line x1=4 y1=20 x2=21 y2=3 /><polyline points="21 16 21 21 16 21"/><line x1=15 y1=15 x2=21 y2=21 /><line x1=4 y1=4 x2=9 y2=9 /></svg>Play order</div>
<div class=seg id=seg>
<button data-m=random><svg viewBox="0 0 24 24"><polyline points="16 3 21 3 21 8"/><line x1=4 y1=20 x2=21 y2=3 /><polyline points="21 16 21 21 16 21"/><line x1=15 y1=15 x2=21 y2=21 /><line x1=4 y1=4 x2=9 y2=9 /></svg>Shuffle</button>
<button data-m=timeline><svg viewBox="0 0 24 24"><circle cx=12 cy=12 r=9 /><polyline points="12 7 12 12 15.5 14"/></svg>Timeline</button>
<button data-m=group><svg viewBox="0 0 24 24"><path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21z"/><circle cx=12 cy=9.5 r=2.5 /></svg><span id=gl>By place</span></button></div>
<div class=hint id=mh></div><div class=chips id=chips></div></div>
<div class=card><div class=lab><svg viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=1.8 stroke-linecap=round stroke-linejoin=round><path d="M9 18V5l12-2v13"/><circle cx=6 cy=18 r=3 /><circle cx=18 cy=16 r=3 /></svg>Music</div>
<div class=song id=sg>…</div>
<div class=row>
<button onclick="go('vol_down')"><svg viewBox="0 0 24 24"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/></svg>Quieter</button>
<button id=mu onclick="go('mute')"><svg id=mui viewBox="0 0 24 24"></svg><span id=mul>Mute</span></button>
<button onclick="go('vol_up')"><svg viewBox="0 0 24 24"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M19 5a10 10 0 0 1 0 14"/></svg>Louder</button></div>
<div class=row>
<button id=mt onclick="go('music_toggle')"><svg id=mti viewBox="0 0 24 24"></svg><span id=mtl>Pause</span></button>
<button onclick="go('music_next')"><svg viewBox="0 0 24 24"><polygon points="5 4 15 12 5 20 5 4"/><line x1=19 y1=5 x2=19 y2=19 /></svg>Next song</button></div>
<div class=vol><i id=vb></i></div></div>
<div class=card><div class=lab><svg viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=1.8 stroke-linecap=round stroke-linejoin=round><rect x=2 y=4 width=20 height=13 rx=2 /><line x1=8 y1=21 x2=16 y2=21 /><line x1=12 y1=17 x2=12 y2=21 /></svg>Screen<span class=pill id=tvp>…</span></div>
<div class=row><button id=tvb onclick="tvToggle()"><svg viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=1.7 stroke-linecap=round><path d="M18.4 6.6a9 9 0 1 1-12.8 0"/><line x1=12 y1=2 x2=12 y2=12 /></svg><span id=tvl>Turn off</span></button>
<button id=sce onclick="schedSave(null)"><svg viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=1.7 stroke-linecap=round stroke-linejoin=round><circle cx=12 cy=12 r=9 /><polyline points="12 7 12 12 15.5 14"/></svg><span id=scl>Nightly sleep</span></button></div>
<div class=tm><label>Sleep at<input type=time id=toff></label><label>Wake at<input type=time id=ton></label></div>
<div class=row><button onclick="schedSave(true)"><span>Save times</span></button></div>
<div class=hint id=sh2></div></div>
<div class=card><div class=lab><svg viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=1.8 stroke-linecap=round stroke-linejoin=round><circle cx=12 cy=12 r=3 /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3h0a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5h0a1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8v0a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>Advanced</div>
<div class=row>
<button onclick="go('clear_popups');$('ah').textContent='Pop-ups cleared. If one is still on the TV, try Restart Pi.'"><span>Clear TV pop-ups</span></button>
<button onclick="restartPi()"><span>Restart Pi</span></button></div>
<div class=hint id=ah>Restart takes about a minute; photos and music come back by themselves.</div></div>
<div class=foot id=ft>Home Wi-Fi only</div>
<script>
const PLAY='<polygon points="6 3 20 12 6 21 6 3"/>',PAUSE='<rect x=6 y=4 width=4 height=16 /><rect x=14 y=4 width=4 height=16 />',
SPK='<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M19 5a10 10 0 0 1 0 14"/>',
OFF='<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1=23 y1=9 x2=17 y2=15 /><line x1=17 y1=9 x2=23 y2=15 />';
let muted=false,last='';
async function go(a){if(navigator.vibrate)navigator.vibrate(12);const n=a==='mute'&&muted?'unmute':a;
try{const r=await fetch('/api/'+n,{method:'POST',headers:{'X-Frame-Remote':'1'}});paint(await r.json())}catch(e){}}
function $(i){return document.getElementById(i)}
function restartPi(){if(!confirm('Restart the Pi? The TV goes blank for about a minute.'))return;go('pi_restart');$('ah').textContent='Restarting… this page reconnects in about a minute.'}
let mtimer=0,mlast='';
function menu(open,id){const b=open?JSON.stringify({open:true,id:id||cur}):'{"open":false}';if(open&&b===mlast&&id!==undefined)return;mlast=open?b:'';
try{fetch('/api/menu',{method:'POST',headers:{'X-Frame-Remote':'1','Content-Type':'application/json'},body:b})}catch(e){}}
function mid(){const p=document.querySelector('.panel'),r=p.getBoundingClientRect(),c=r.top+r.height/2;let best=cur,d=1e9;
document.querySelectorAll('.ti').forEach(e=>{const q=e.getBoundingClientRect(),x=Math.abs(q.top+q.height/2-c);if(x<d){d=x;best=e.dataset.id}});return best}
function sheet(o){$('sh').className=o?'sheet open':'sheet';clearInterval(mtimer);
if(o){mlast='';menu(true,cur);mtimer=setInterval(()=>{mlast='';menu(true,mid())},8000)}else menu(false)}
let mwait=0;document.addEventListener('DOMContentLoaded',()=>{document.querySelector('.panel').addEventListener('scroll',()=>{clearTimeout(mwait);mwait=setTimeout(()=>menu(true,mid()),120)})});
async function pick(id){clearInterval(mtimer);$('sh').className='sheet';if(id===cur){menu(false);return}
try{await fetch('/api/menu',{method:'POST',headers:{'X-Frame-Remote':'1','Content-Type':'application/json'},body:JSON.stringify({open:true,id:id,chosen:true})})}catch(e){}
await new Promise(r=>setTimeout(r,1100));last='';$('pn').textContent='Switching…';
try{const r=await fetch('/api/trip/'+id,{method:'POST',headers:{'X-Frame-Remote':'1'}});paint(await r.json())}catch(e){}}
let cur='';const CHECK='<svg viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=2.2 stroke-linecap=round stroke-linejoin=round><polyline points="20 6 9 17 4 12"/></svg>';
function paintTrips(s){cur=s.trip;const t=(s.trips||[]).find(x=>x.id===s.trip);
if(t){$('tn').textContent=t.name;$('ts').textContent=[t.subtitle,t.count+' photos'].filter(Boolean).join(' · ');$('tc').src='/thumb/'+t.id+'/'+t.cover+'.jpg'}
$('tl').innerHTML=(s.trips||[]).map(t=>'<button class=ti data-id="'+t.id+'"><img src="/thumb/'+t.id+'/'+t.cover+'.jpg" alt=""><span class=tt><b>'+t.name+'</b><small>'+[t.subtitle,t.count+' photos'].filter(Boolean).join(' · ')+'</small></span>'+(t.id===s.trip?CHECK:'')+'</button>').join('');
document.querySelectorAll('.ti').forEach(b=>b.onclick=()=>pick(b.dataset.id))}
const HINT={random:'Photos in a different order each round.',timeline:'Oldest to newest, as the trip happened.',group:'One place at a time, in the order you visited.'};
async function order(m,v){if(navigator.vibrate)navigator.vibrate(12);try{const r=await fetch('/api/play',{method:'POST',headers:{'X-Frame-Remote':'1','Content-Type':'application/json'},body:JSON.stringify({mode:m,value:v||''})});if(r.ok){last='';paint(await r.json())}}catch(e){}}
function paintOrder(s){document.querySelectorAll('#seg button').forEach(b=>{b.className=b.dataset.m===s.mode?'on':'';b.onclick=()=>order(b.dataset.m,'')});
$('gl').textContent=s.group_label||'By place';$('mh').textContent=s.mode==='group'?(s.group_hint||HINT.group):(HINT[s.mode]||'');const g=s.groups||[];
$('chips').innerHTML=s.mode==='group'?[{name:'',count:g.reduce((a,x)=>a+x.count,0),label:s.group_all||'All places'}].concat(g).map(x=>'<button data-v="'+x.name.replace(/"/g,'&quot;')+'" class="'+((s.value||'')===x.name?'on':'')+'">'+(x.label||x.name)+'<small>'+x.count+'</small></button>').join(''):'';
document.querySelectorAll('#chips button').forEach(b=>b.onclick=()=>order('group',b.dataset.v))}
let SC={enabled:true,off:'23:30',on:'08:00'},tvs='';
function t12(t){const [h,m]=t.split(':').map(Number);return ((h+11)%12+1)+':'+String(m).padStart(2,'0')+(h<12?' AM':' PM')}
async function tvToggle(){if(navigator.vibrate)navigator.vibrate(12);const on=tvs==='on'||tvs==='to-on';
try{const r=await fetch('/api/'+(on?'tv_off':'tv_on'),{method:'POST',headers:{'X-Frame-Remote':'1'}});paint(await r.json())}catch(e){}}
async function schedSave(en){if(navigator.vibrate)navigator.vibrate(12);const b={off:$('toff').value||SC.off,on:$('ton').value||SC.on};
if(en===null)b.enabled=!SC.enabled;try{const r=await fetch('/api/schedule',{method:'POST',headers:{'X-Frame-Remote':'1','Content-Type':'application/json'},body:JSON.stringify(b)});paint(await r.json())}catch(e){}}
function paintTv(s){tvs=s.tv;SC=s.schedule||SC;const on=tvs==='on'||tvs==='to-on';
$('tvp').textContent=tvs==='on'?'TV on':tvs==='to-on'?'Waking…':tvs==='standby'?'TV asleep':'TV unknown';$('tvp').className='pill'+(on?' live':'');
$('tvl').textContent=on?'Turn off':'Turn on';$('tvb').className=on?'':'on';$('scl').textContent=SC.enabled?'Nightly sleep: on':'Nightly sleep: off';$('sce').className=SC.enabled?'on':'';
if(document.activeElement!==$('toff'))$('toff').value=SC.off;if(document.activeElement!==$('ton'))$('ton').value=SC.on;
$('sh2').textContent=SC.enabled?'Sleeps at '+t12(SC.off)+', wakes at '+t12(SC.on)+'. Photos and music pause while the TV sleeps.':'Schedule is off: the TV stays on until you turn it off.'}
function paint(s){paintTv(s);paintTrips(s);paintOrder(s);muted=s.muted;$('sg').textContent=s.music;$('pn').textContent=s.photo_name||s.photo;
$('pm').textContent=[s.photo_place,s.photo_date].filter(Boolean).join(' · ');$('pf').textContent=s.photo_fact||'';
if(s.photo_id&&s.photo_id!==last){last=s.photo_id;$('th').style.opacity=0;$('th').onload=()=>$('th').style.opacity=1;$('th').src='/thumb/'+s.trip+'/'+s.photo_id+'.jpg'}
$('mui').innerHTML=muted?OFF:SPK;$('mul').textContent=muted?'Unmute':'Mute';$('mu').className=muted?'on':'';
$('mti').innerHTML=s.music_paused?PLAY:PAUSE;$('mtl').textContent=s.music_paused?'Play':'Pause';
$('pti').innerHTML=s.photo_paused?PLAY:PAUSE;$('ptl').textContent=s.photo_paused?'Play':'Pause';
$('vb').style.width=(s.volume==null?0:Math.min(100,s.volume))+'%'}
async function load(){try{const r=await fetch('/api/status');if(r.ok)paint(await r.json())}catch(e){}}
load();setInterval(load,3000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)load()})
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    server_version = "frame"

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if not authorized(self.headers):
            if self.path == "/": return self.send(200, LOGIN.replace("{extra}", FORGOT if os.path.exists(TG_CONF) else "").replace("{msg}", ""), "text/html; charset=utf-8")
            return self.send(403, '{"error":"login required"}')
        if self.path == "/": return self.send(200, PAGE, "text/html; charset=utf-8")
        if self.path == "/api/status": return self.send(200, json.dumps(status()))
        if self.path.startswith("/thumb/") and self.path.endswith(".jpg"):
            parts = self.path[7:].split("/")
            if len(parts) == 2 and parts[1][:-4].isdigit() and trip_dir(parts[0]):
                try:
                    return self.send(200, open(os.path.join(trip_dir(parts[0]), "thumbs", parts[1]), "rb").read(), "image/jpeg")
                except OSError:
                    pass
        self.send(404, '{"error":"not found"}')

    def session(self, c):
        exp = int(time.time()) + 90 * 86400
        self.send_response(303)
        self.send_header("Location", "/")
        self.send_header("Set-Cookie", "%s=%s; Max-Age=%d; Path=/; HttpOnly; SameSite=Lax%s" % (COOKIE, sign(c["secret"], exp), 90 * 86400, "; Secure" if TLS else ""))
        self.send_header("Content-Length", "0")
        self.end_headers()

    def forgot(self):
        ip = self.client_address[0]
        if blocked(ip) or not os.path.exists(TG_CONF):
            return self.send(200, LOGIN.replace("{extra}", FORGOT if os.path.exists(TG_CONF) else "").replace("{msg}", "Not available right now."), "text/html; charset=utf-8")
        msg = reset_send()
        self.send(200, LOGIN.replace("{extra}", CODEFORM).replace("{msg}", msg), "text/html; charset=utf-8")

    def code(self):
        ip = self.client_address[0]
        n = int(self.headers.get("Content-Length") or 0)
        entered = ""
        for kv in self.rfile.read(min(n, 100)).decode(errors="ignore").split("&"):
            if kv.startswith("code="): entered = kv[5:]
        c = conf()
        if blocked(ip):
            return self.send(429, LOGIN.replace("{extra}", "").replace("{msg}", "Too many tries. Wait 5 minutes."), "text/html; charset=utf-8")
        if c and reset_check(entered):
            return self.session(c)
        FAILS.setdefault(ip, []).append(time.time())
        time.sleep(1)
        self.send(401, LOGIN.replace("{extra}", FORGOT if os.path.exists(TG_CONF) else "").replace("{msg}", "Wrong or expired code. Ask for a new one."), "text/html; charset=utf-8")

    def login(self):
        ip = self.client_address[0]
        n = int(self.headers.get("Content-Length") or 0)
        pin = ""
        for kv in self.rfile.read(min(n, 200)).decode(errors="ignore").split("&"):
            if kv.startswith("pin="): pin = kv[4:]
        c = conf()
        if blocked(ip): return self.send(429, LOGIN.replace("{extra}", "").replace("{msg}", "Too many tries. Wait 5 minutes."), "text/html; charset=utf-8")
        if c and hmac.compare_digest(pin_hash(c["salt"], pin), c["pin_hash"]):
            exp = int(time.time()) + 90 * 86400
            body = b""
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", "%s=%s; Max-Age=%d; Path=/; HttpOnly; SameSite=Lax%s" % (COOKIE, sign(c["secret"], exp), 90 * 86400, "; Secure" if TLS else ""))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        FAILS.setdefault(ip, []).append(time.time())
        time.sleep(1)
        self.send(401, LOGIN.replace("{extra}", FORGOT if os.path.exists(TG_CONF) else "").replace("{msg}", "Wrong PIN."), "text/html; charset=utf-8")

    def do_POST(self):
        if self.path == "/login": return self.login()
        if self.path == "/forgot": return self.forgot()
        if self.path == "/code": return self.code()
        if not authorized(self.headers): return self.send(403, '{"error":"login required"}')
        if self.headers.get("X-Frame-Remote") != "1": return self.send(400, '{"error":"bad request"}')
        if self.path == "/api/menu":
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 500)) or b"{}")
            except ValueError:
                return self.send(400, '{"error":"bad request"}')
            if body.get("open"):
                trips = all_trips()
                ids = [t["id"] for t in trips]
                hi = body.get("id") if body.get("id") in ids else current_trip()
                write_menu({"ids": ids, "items": trips, "hi": hi, "cur": current_trip(), "chosen": bool(body.get("chosen")), "ts": time.time()})
            else:
                write_menu(None)
            return self.send(200, '{"ok":true}')
        if self.path.startswith("/api/trip/"):
            if not play(self.path[10:]): return self.send(404, '{"error":"no such trip"}')
            time.sleep(0.8)
            return self.send(200, json.dumps(status()))
        if self.path == "/api/play":
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 2000)) or b"{}")
            except ValueError:
                return self.send(400, '{"error":"bad request"}')
            if not play(current_trip(), body.get("mode"), body.get("value", "")): return self.send(400, '{"error":"cannot play that"}')
            time.sleep(0.8)
            return self.send(200, json.dumps(status()))
        if self.path == "/api/schedule":
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 500)) or b"{}")
            except ValueError:
                return self.send(400, '{"error":"bad request"}')
            save_schedule(body)
            return self.send(200, json.dumps(status()))
        if self.path.startswith("/api/") and act(self.path[5:]):
            time.sleep(0.15)
            return self.send(200, json.dumps(status()))
        self.send(404, '{"error":"not found"}')


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--display-mode":
        print(display_mode(current_trip()))
        sys.exit(0)
    if len(sys.argv) == 2 and sys.argv[1] == "--make-playlist":
        tid = current_trip()
        m, v = trip_mode(tid)
        print(write_playlist(tid, m, v))
        sys.exit(0)
    if len(sys.argv) == 3 and sys.argv[1] == "--set-pin":
        if len(sys.argv[2]) < 8:
            print("PIN must be at least 8 characters"); sys.exit(1)
        salt = secrets.token_hex(8)
        old = conf() or {}
        json.dump({"salt": salt, "pin_hash": pin_hash(salt, sys.argv[2]), "secret": old.get("secret") or secrets.token_hex(24)}, open(CONF, "w"))
        os.chmod(CONF, 0o600)
        print("PIN saved")
        sys.exit(0)
    threading.Thread(target=scheduler, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    if TLS:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(CERT, KEY)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    srv.serve_forever()
