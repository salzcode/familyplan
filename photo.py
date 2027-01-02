# Runs in the GitHub Action before the screenshot. Writes, when it can:
#   photo.png       262x364 portrait photo for the right-hand panel (weekdays)
#   photo_wide.png  800x480 landscape photo for the full-screen Shabbat view
#   shabbat.json    this week's candle-lighting / havdalah times from Hebcal
# Photos come from both albums (ALBUMS below), but only the ones with people in them (PEOPLE_ONLY). Each photo is cropped around the faces in it (OpenCV YuNet face finder),
# so heads are kept whole and a little space is left above the tallest one; with no faces found (or no
# face model) it falls back to a centered crop that favors the top.
# A different photo is chosen every 5 minutes (each render). The Shabbat screen picks landscape photos most
# of the time because they fill the 800x480 screen best. If anything fails, the page falls back gracefully.
import hashlib, io, json, os, re, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from PIL import Image, ImageEnhance, ImageOps

FACE_MODEL = "face_detection_yunet_2023mar.onnx"   # downloaded by the GitHub job
ALBUM = "https://photos.app.goo.gl/VMJ2V5y3sFzX3j5z9"
# This repo is public, so the second album's link lives in a GitHub Actions secret, never in the code.
ALBUMS = [("Salz Frame Photos", ALBUM),
          ("Panamobkin", os.environ.get("PANAMOBKIN_ALBUM", "").strip())]
ONLY_ALBUM = "Panamobkin"           # show just this album...
ONLY_UNTIL = date(2027, 1, 9)       # ...until this day starts (Eastern); from then on, all the albums are mixed
PEOPLE_ONLY = True                  # show only photos where the face finder sees someone
PEOPLE_FILE = "people.json"         # which photos have people; the GitHub job keeps it from one render to the next
SCAN_SECONDS = 75                   # most time one render spends checking new photos; the next one carries on
TZ = ZoneInfo("America/New_York")
HEBCAL_GEONAMEID = 4180439          # Atlanta, GA — change for a different city (geonames.org id)
ZOOM_OUT = 1.2   # 20% more room around the faces
PANEL = (262, 364)                  # weekday photo box
WIDE = (800, 480)                   # Shabbat full screen
CHANGE_EVERY_MINUTES = 5            # a new photo every render
LANDSCAPE_MIN_RATIO = 1.30          # width/height at or above this counts as a wide photo
WIDE_SHARE_PCT = 80                 # percent of Shabbat slots that pick a wide photo (the rest pick from the whole album)
PALETTE = [(0,0,0),(255,255,255),(208,32,26),(242,197,0),(28,138,60),(27,79,191)]
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"}

def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return r.read()

VIDEO = "76647426"   # Google marks the videos in an album with this

def photo_entries(items):
    """[(id, url, width, height)] from Google's list of album items, leaving out videos and anything tiny."""
    out = []
    for it in items or []:
        try:
            pid, (url, w, h) = it[0], it[1][:3]
            if isinstance(it[-1], dict) and VIDEO in it[-1]:
                continue
            if url.startswith("https://lh3.googleusercontent.com/") and w > 300 and h > 300:
                out.append((pid, url, w, h))
        except (TypeError, ValueError, IndexError, AttributeError):
            continue
    return out

def next_page(key, auth, token):
    """The album's next batch, from the same request the Google Photos page makes as you scroll."""
    rpc = json.dumps([[["snAcKc", json.dumps([key, token, None, auth]), None, "generic"]]])
    req = urllib.request.Request("https://photos.google.com/_/PhotosUi/data/batchexecute?rpcids=snAcKc&rt=c",
                                 data=urllib.parse.urlencode({"f.req": rpc}).encode(), headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8", "ignore")
    for line in text.splitlines():
        if line.startswith('[["wrb.fr","snAcKc"'):
            return json.loads(json.loads(line)[0][2])
    raise ValueError("no album data in the reply")

def album_photos(link, name):
    """[(id, url, width, height)] for every photo in a shared album. The album's web page lists only the first
    batch (about 300); the rest come a batch at a time. Never print the link or its key: the logs are public."""
    html = get(link).decode("utf-8", "ignore")
    found, total = {}, None
    try:
        key, auth = re.search(r"id:'snAcKc'.*?request:\[\"([^\"]+)\",[^\]]*?\"([^\"]+)\"\]", html).groups()
        data = json.loads(re.search(r"AF_initDataCallback\(\{key: 'ds:1', hash: '\d+', data:(.*?), sideChannel: \{\}\}\);</script>",
                                    html, re.S).group(1))
        try: total = data[3][21]                       # how many items Google says the album holds
        except (TypeError, IndexError): pass
        pages, used = 0, set()
        while True:
            pages += 1
            for p in photo_entries(data[1]): found.setdefault(p[0], p)
            token = data[2]
            if not token or token in used or pages >= 100:
                break
            used.add(token)
            data = next_page(key, auth, token)
        print(f"{name}: found {len(found)} photos in {pages} page(s); Google lists {total} items")
    except Exception as e:
        # Google changed something, or a later batch failed: keep what we have, plus whatever the page itself shows
        print(f"{name}: couldn't read the whole album ({type(e).__name__})", file=sys.stderr)
        if not found:
            for u, w, h in re.findall(r'\["(https://lh3\.googleusercontent\.com/pw/[^"]+)",(\d+),(\d+)', html):
                if int(w) > 300 and int(h) > 300: found.setdefault(u, (u, u, int(w), int(h)))
        print(f"{name}: using {len(found)} photos; Google lists {total} items")
    return list(found.values())

def all_photos():
    """[(url, width, height)] from every album, in a fixed shuffled order so the albums are mixed together.
    Before ONLY_UNTIL it's just ONLY_ALBUM, unless that album can't be read: then the others fill in."""
    if datetime.now(TZ).date() < ONLY_UNTIL:
        photos = merge([a for a in ALBUMS if a[0] == ONLY_ALBUM])
        if photos:
            print(f"showing only {ONLY_ALBUM} until {ONLY_UNTIL}")
            return photos
    return merge(ALBUMS)

def merge(albums):
    merged = {}
    for name, link in albums:
        if not link:
            print(f"{name}: no link set, skipping"); continue
        try:
            for p in album_photos(link, name): merged.setdefault(p[0], p)
        except Exception as e:                         # one album failing doesn't stop the other
            print(f"{name}: skipped ({type(e).__name__})", file=sys.stderr)
    return [p[1:] for p in sorted(merged.values(), key=lambda p: hashlib.sha1(p[0].encode()).digest())]

def face_size(url):
    """The biggest face's width as a share of the photo's longer side (0 = nobody found)."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(get(url + "=w960-h960")))).convert("RGB")
    faces = find_faces(img)
    return round(faces[0][2] / max(img.size), 4) if faces else 0

def with_people(photos):
    """Only the photos with people in them. Each photo is checked once and remembered in PEOPLE_FILE (under a
    scrambled id). If nothing can be checked, every photo is used, so the display never goes blank."""
    key = lambda p: hashlib.sha1(p[0].encode()).hexdigest()
    try: known = json.load(open(PEOPLE_FILE))
    except (OSError, ValueError): known = {}
    new = [p for p in photos if key(p) not in known]
    if new and can_find_faces():
        stop, failed = time.time() + SCAN_SECONDS, 0
        check = lambda p: face_size(p[0]) if time.time() < stop else None
        with ThreadPoolExecutor(8) as pool:
            jobs = {pool.submit(check, p): p for p in new}
            for job in as_completed(jobs):
                try: size = job.result()
                except Exception: failed += 1; continue   # try it again next time
                if size is not None: known[key(jobs[job])] = size
        json.dump(known, open(PEOPLE_FILE, "w"))
        print(f"checked {sum(key(p) in known for p in new)} of {len(new)} new photos for people ({failed} failed)")
    people = [p for p in photos if known.get(key(p), 0) > 0]
    print(f"{len(people)} of {len(photos)} photos have people in them")
    return people or photos

def dither(img):
    pal = Image.new("P", (1, 1))
    flat = [c for rgb in PALETTE for c in rgb]
    pal.putpalette(flat + flat[:3] * (256 - len(PALETTE)))
    return img.quantize(palette=pal, dither=Image.Dither.FLOYDSTEINBERG).convert("RGB")

def can_find_faces():
    try: import cv2
    except ImportError: return False
    try: cv2.setLogLevel(2)                            # errors only; it's chatty otherwise
    except AttributeError: pass
    return os.path.exists(FACE_MODEL)

def find_faces(img):
    """Face boxes (x, y, w, h) in img's pixels, biggest first. Faces far in the background are dropped."""
    try:
        import cv2, numpy as np
    except ImportError:
        return []
    if not os.path.exists(FACE_MODEL):
        return []
    scale = min(1.0, 960 / max(img.size))   # YuNet is quick and accurate at about this size
    small = img.resize((round(img.width * scale), round(img.height * scale))) if scale < 1 else img
    bgr = cv2.cvtColor(np.array(small), cv2.COLOR_RGB2BGR)
    det = cv2.FaceDetectorYN.create(FACE_MODEL, "", small.size, 0.7, 0.3, 5000)
    _, found = det.detect(bgr)
    if found is None:
        return []
    faces = sorted(([float(v) / scale for v in f[:4]] for f in found), key=lambda f: -f[2] * f[3])
    big = faces[0][2]
    return [f for f in faces if f[2] >= big * 0.35]   # people far in the background don't steer the crop

def crop_box(w, h, faces, size):
    """The crop (left, top, right, bottom) with the target's shape that keeps the faces in frame."""
    aspect = size[0] / size[1]
    cw = min(w, h * aspect); ch = cw / aspect          # the biggest crop that fits
    if not faces:
        left, top = (w - cw) / 2, (h - ch) * 0.2       # favor the top, where faces usually are
        return (left, top, left + cw, top + ch)
    # Framing priorities: 1) every face in the crop 2) faces at the top, with 10% of the
    # frame as space above the highest head 3) the group centered left to right.
    head = min(f[1] - f[3] * 0.3 for f in faces)       # top of the highest head (hair above the face box)
    chin = max(f[1] + f[3] * 1.1 for f in faces)       # bottom of the lowest face
    fx0 = min(f[0] - f[2] * 0.25 for f in faces); fx1 = max(f[0] + f[2] * 1.25 for f in faces)
    need = min(cw, max(fx1 - fx0, (chin - head) / 0.9 * aspect))   # smallest crop that still holds every face
    full = cw
    cw = max(need, full * 0.4)                         # usually no closer than 40% of the frame (sharpness)
    fits_top = (h - head) / 0.9 * aspect               # faces low in the photo: zoom in further so heads still reach the top
    if fits_top < cw:
        cw = max(need, fits_top, full * 0.25)
    cw = min(cw * ZOOM_OUT, full); ch = cw / aspect
    if fx1 - fx0 <= cw:
        cx = (fx0 + fx1) / 2
    else:
        # the group is wider than the crop: slide across and keep the most (and biggest) faces whole
        def score(left):
            return sum(f[2] * f[3] for f in faces if f[0] >= left and f[0] + f[2] <= left + cw)
        lefts = [max(0.0, min(w - cw, f[0] - f[2] * 0.3)) for f in faces] + \
                [max(0.0, min(w - cw, f[0] + f[2] * 1.3 - cw)) for f in faces]
        best = max(lefts, key=lambda l: (score(l), -abs(l + cw / 2 - (fx0 + fx1) / 2)))
        cx = best + cw / 2
    left = max(0.0, min(w - cw, cx - cw / 2))
    top = max(0.0, min(h - ch, head - ch * 0.10))      # 10% of the frame above the highest head
    return (left, top, left + cw, top + ch)

def prepare(img, size):
    img = ImageOps.exif_transpose(img).convert("RGB")
    faces = find_faces(img)
    box = crop_box(img.width, img.height, faces, size)
    out = img.crop(tuple(round(v) for v in box)).resize(size, Image.Resampling.LANCZOS)
    out = ImageEnhance.Color(out).enhance(1.4)         # e-ink colors are muted; push them a bit
    out = ImageEnhance.Contrast(out).enhance(1.15)
    return dither(out), faces, box

def make(photos, size, out, salt, wide_pct=0):
    """Pick this slot's photo from the whole album (wide_pct % of slots pick a landscape photo), crop it, save it."""
    slot = int(datetime.now(TZ).timestamp() // (60 * CHANGE_EVERY_MINUTES))
    wide = [p for p in photos if p[1] / p[2] >= LANDSCAPE_MIN_RATIO]
    pool = wide if wide and (slot * 37) % 100 < wide_pct else photos
    url = pool[(slot * 7919 + salt) % len(pool)][0]    # steps through the album in a shuffled-looking but stable order
    done, faces, box = prepare(Image.open(io.BytesIO(get(url + "=w2000-h2000"))), size)
    done.save(out)
    print(f"{out}: slot {slot}, {len(photos)} photos ({len(wide)} wide), picked from {'wide' if pool is wide else 'all'} ({len(pool)}), "
          f"{len(faces)} face(s), crop {[round(v) for v in box]}")

def shabbat():
    now = datetime.now(TZ)
    fri = now.date() + timedelta(days=(4 - now.weekday()) % 7)   # this week's Friday (Sat -> yesterday)
    if now.weekday() == 5:
        fri = now.date() - timedelta(days=1)
    url = (f"https://www.hebcal.com/shabbat?cfg=json&geonameid={HEBCAL_GEONAMEID}&M=on"
           f"&gy={fri.year}&gm={fri.month}&gd={fri.day}")
    items = json.loads(get(url)).get("items", [])
    pick = lambda cat: next((i for i in items if i.get("category") == cat), None)
    c, h, p = pick("candles"), pick("havdalah"), pick("parashat")
    data = {"candles": c and c["date"], "havdalah": h and h["date"],
            "parasha": p and p.get("title"), "location": HEBCAL_GEONAMEID}
    json.dump(data, open("shabbat.json", "w"))
    print("shabbat.json", data)

if __name__ == "__main__":
    for step in (shabbat,):
        try: step()
        except Exception as e: print("shabbat times skipped:", e, file=sys.stderr)
    try:
        photos = all_photos()
        print(f"found {len(photos)} photos in all")
        if PEOPLE_ONLY: photos = with_people(photos)
        make(photos, PANEL, "photo.png", 0)
        make(photos, WIDE, "photo_wide.png", 3, WIDE_SHARE_PCT)
    except Exception as e:
        print("photo skipped:", e, file=sys.stderr)
