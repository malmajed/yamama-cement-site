"""Monitor Yamama Cement's old Riyadh plant land with free Sentinel-2 imagery.

Reads Sentinel-2 L2A Cloud-Optimised GeoTIFFs from the public AWS bucket
(sentinel-cogs, Element 84 / ESA Copernicus data), crops the site, and keeps:
  land/latest.jpg        newest clear image
  land/YYYY.jpg          one December image per year (history mode)
  land/YYYY-MM.jpg       newest clear image of each month
  land.json              scene log with a simple change index

Two sites: the old plant land (default, files in land/ and land.json) and the
new Al-Halal North plant near Al-Kharj (--site new, files in land/new/ and
land_new.json).

Usage:
  python3 tools/land_monitor.py [--site new]            # daily check
  python3 tools/land_monitor.py [--site new] --history  # rebuild yearly images
Needs: pip install rasterio pillow numpy
"""
import json, os, re, sys, datetime as dt, urllib.request
import numpy as np, rasterio
from rasterio.windows import from_bounds
from rasterio.warp import transform as wt
from rasterio.features import rasterize
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITES = {
    "old": dict(tile=("38", "R", "PN"), center=(24.613, 46.794), half=2500, out="land", json="land.json", first=2019,
                # Approximate outline of the cleared site, digitised from imagery (lat, lon)
                poly=[[24.62089,46.77584],[24.62389,46.78181],[24.62375,46.79391],[24.61999,46.79435],[24.62014,46.80842],[24.61028,46.81396],[24.60642,46.81539],[24.60355,46.81065],[24.60574,46.79686],[24.60765,46.788],[24.60911,46.77962],[24.61233,46.77473],[24.61683,46.77578]]),
    "new": dict(tile=("38", "R", "QN"), center=(24.6982, 47.5449), half=4000, out="land/new", json="land_new.json", first=2017,
                # Approximate outline of the fenced plant compound, digitised from imagery (lat, lon)
                poly=[[24.72752,47.53181],[24.70316,47.55729],[24.68647,47.53796],[24.70993,47.50821]]),
}
SITE = sys.argv[sys.argv.index("--site") + 1] if "--site" in sys.argv else "old"
S = SITES[SITE]
TILE, CENTER, HALF, POLY = S["tile"], S["center"], S["half"], S["poly"]
OUT = os.path.join(ROOT, S["out"]); JSON = os.path.join(ROOT, S["json"])
os.makedirs(OUT, exist_ok=True)
BUCKET = "https://sentinel-cogs.s3.us-west-2.amazonaws.com"
PX = 800                           # output image size

xs, ys = wt("EPSG:4326", "EPSG:32638", [CENTER[1]], [CENTER[0]])
X0, Y0 = xs[0], ys[0]
BOUNDS = (X0 - HALF, Y0 - HALF, X0 + HALF, Y0 + HALF)
px, py = wt("EPSG:4326", "EPSG:32638", [p[1] for p in POLY], [p[0] for p in POLY])

def mask(n):
    t = rasterio.transform.from_bounds(*BOUNDS, n, n)
    return rasterize([({"type": "Polygon", "coordinates": [list(zip(px, py)) + [(px[0], py[0])]]}, 1)], out_shape=(n, n), transform=t).astype(bool)

def scenes(year, month):
    z, b, sq = TILE
    url = f"{BUCKET}/?list-type=2&prefix=sentinel-s2-l2a-cogs/{z}/{b}/{sq}/{year}/{month}/&delimiter=/"
    xml = urllib.request.urlopen(url, timeout=60).read().decode()
    return sorted(set(re.findall(r"(S2[ABC]_\d\dR\w\w_\d{8}_\d_L2A)/", xml)))

def base(sid):
    z, b, sq = TILE; d = sid.split("_")[2]
    return f"{BUCKET}/sentinel-s2-l2a-cogs/{z}/{b}/{sq}/{d[:4]}/{int(d[4:6])}/{sid}"

def read(sid, band, n):
    with rasterio.open(f"{base(sid)}/{band}.tif") as src:
        return src.read(window=from_bounds(*BOUNDS, src.transform), out_shape=(src.count, n, n), boundless=True, fill_value=0)

def clear_fraction(sid):
    scl = read(sid, "SCL", 250)[0]
    bad = np.isin(scl, [0, 1, 3, 8, 9, 10])          # no data, saturated, shadow, cloud, cirrus
    return 1 - bad.mean()

def image(sid):
    # True colour from the raw 10 m bands with a contrast stretch. The ready-made TCI
    # preview clips bright desert ground to white, which washes the site out.
    a = np.stack([read(sid, b, 500)[0] for b in ("B04", "B03", "B02")]).astype("float32")
    a = np.clip((a - 1000) / 10000, 0, None)            # L2A offset (baseline 04.00+), to reflectance
    lo, hi = np.percentile(a, 1, axis=(1, 2), keepdims=True), np.percentile(a, 99.5, axis=(1, 2), keepdims=True)
    a = np.clip((a - lo.mean()) / (hi.max() - lo.mean()), 0, 1) ** 0.9   # one stretch for all bands keeps colours true
    im = Image.fromarray((a * 255).astype("uint8").transpose(1, 2, 0)).resize((PX, PX), Image.LANCZOS)
    return im.filter(ImageFilter.UnsharpMask(radius=1.5, percent=80, threshold=2))

def change(a, b):
    m = mask(PX)
    g1 = np.asarray(a.convert("L"), float); g2 = np.asarray(b.convert("L"), float)
    g1 = (g1 - g1[m].mean()) / (g1[m].std() + 1e-6); g2 = (g2 - g2[m].mean()) / (g2[m].std() + 1e-6)
    return round(float((np.abs(g1 - g2)[m] > 1.0).mean() * 100), 2)   # % of site pixels that changed clearly

def save(img, name):
    img.save(os.path.join(OUT, name), quality=85)

def history():
    out = []
    for y in range(S["first"], dt.date.today().year + 1):
        for sid in sorted(scenes(y, 12) or scenes(y, 11), key=lambda s: s.split("_")[2], reverse=True):
            c = clear_fraction(sid)
            if c > 0.98:
                save(image(sid), f"{y}.jpg"); out.append({"year": y, "scene": sid, "date": sid.split("_")[2]}); print(y, sid, round(c, 3)); break
    return out

def daily():
    path = JSON
    D = json.load(open(path)) if os.path.exists(path) else {"log": []}
    last = D["log"][-1]["scene"] if D["log"] else ""
    today = dt.date.today(); prev = today.replace(day=1) - dt.timedelta(days=1)
    cand = [s for s in scenes(prev.year, prev.month) + scenes(today.year, today.month) if s.split("_")[2] > (last.split("_")[2] if last else "0")]
    prev_img = Image.open(os.path.join(OUT, "latest.jpg")) if os.path.exists(os.path.join(OUT, "latest.jpg")) else None
    for sid in sorted(cand, key=lambda s: s.split("_")[2]):
        c = clear_fraction(sid)
        d = sid.split("_")[2]; iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        if c < 0.95:
            print("cloudy", sid, round(c, 3)); continue
        img = image(sid); ch = change(prev_img, img) if prev_img else None
        save(img, "latest.jpg"); save(img, f"{iso[:7]}.jpg"); prev_img = img
        D["log"].append({"date": iso, "scene": sid, "clear": round(c * 100, 1), "change": ch}); print("saved", sid, ch)
    D["checked"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    D["poly"] = POLY; D["bounds"] = [CENTER, HALF]
    D["polyPx"] = [[round((x - BOUNDS[0]) / (2 * HALF), 4), round((BOUNDS[3] - y) / (2 * HALF), 4)] for x, y in zip(px, py)]
    json.dump(D, open(path, "w"), ensure_ascii=False, indent=1)

if __name__ == "__main__":
    if "--history" in sys.argv:
        H = history(); p = JSON
        D = json.load(open(p)) if os.path.exists(p) else {"log": []}
        D["history"] = H; json.dump(D, open(p, "w"), ensure_ascii=False, indent=1)
    daily()
