#!/usr/bin/env python3
"""Make an album folder from a captions file.

  make_album.py <album-id> "<Album name>" captions.json [subtitle]

captions.json is a list of {"src": "/path/photo.jpg", "name": "Short title", "fact": "One plain sentence.",
"place": "Place name", "date": "April 2023", "ts": "2023-04-14T15:08:06"} (date/ts optional).
Writes trips/<album-id>/{slides.json,trip.json,src/}; then build the clips with:  python3 anim_trip.py trips/<album-id>
"""
import json, os, shutil, sys
from PIL import Image, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))


def main(album, name, caps_file, subtitle=""):
    d = os.path.join(HERE, "trips", album)
    os.makedirs(os.path.join(d, "src"), exist_ok=True)
    slides = []
    for i, c in enumerate(json.load(open(caps_file)), 1):
        pid = "%02d" % i
        im = ImageOps.exif_transpose(Image.open(c["src"])).convert("RGB")
        im.thumbnail((2800, 2800))
        im.save(os.path.join(d, "src", pid + ".jpg"), quality=92)
        slides.append({"id": pid, "src": "src/%s.jpg" % pid, "name": c["name"], "fact": c["fact"], "place": c["place"],
                       "date": c.get("date", ""), "ts": c.get("ts", "2000-01-01T%02d:00:00" % i)})
    json.dump(slides, open(os.path.join(d, "slides.json"), "w"), indent=1)
    json.dump({"name": name, "subtitle": subtitle, "cover": slides[0]["id"], "group_label": "By place", "group_all": "All places",
               "group_hint": "One place at a time.", "clips_dir": "clips", "display": "1280x720@60", "region": ""},
              open(os.path.join(d, "trip.json"), "w"), indent=1)
    print(album, len(slides), "photos ->", d)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    main(*sys.argv[1:5])
