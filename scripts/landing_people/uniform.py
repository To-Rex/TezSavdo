# Kassirlar formasi: ko'ylak rangini brend rangiga (0x0d7490) o'tkazadi — python -I uniform.py
import os, sys, colorsys
import numpy as np
from PIL import Image
RB = os.environ.get("PEOPLE_SRC", os.path.join(os.getcwd(), "rb"))
OUT = os.environ.get("PEOPLE_OUT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "static", "landing", "people"))
# chiqish: (manba papka, prefiks, rang oralig'i (gradus), to'yinganlik min, yorug'lik min)
JOBS = {"c15": ("Female_Adult_15", (195, 285), 0.12, 0.12), "c08": ("Male_Adult_08", (180, 260), 0.06, 0.38), "c14": ("Male_Adult_14", (40, 200), 0.02, 0.30)}
TEAL_H = 190 / 360.0
def run(out, spec, preview=None):
    folder, (h0, h1), smin, vmin = spec
    src = os.path.join(RB, "src", folder)
    pre = open(os.path.join(src, "prefix.txt")).read().strip()
    im = Image.open(os.path.join(src, pre + "_body_color.tga")).convert("RGB").resize((1024, 1024), Image.LANCZOS)
    hsv = np.asarray(im.convert("HSV")).astype(float) / 255.0
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    mask = (h * 360 >= h0) & (h * 360 <= h1) & (s >= smin) & (v >= vmin)
    # niqobni yumshatish: mayda dog'lar chiqmasin
    from PIL import ImageFilter
    m = Image.fromarray((mask * 255).astype("uint8")).filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.GaussianBlur(1.2))
    m = np.asarray(m).astype(float)[..., None] / 255.0
    rgb = np.asarray(im).astype(float) / 255.0
    lum = (rgb * [0.299, 0.587, 0.114]).sum(-1)
    lum = lum / max(1e-6, np.percentile(lum[mask], 90)) if mask.any() else lum
    teal = np.array(colorsys.hsv_to_rgb(TEAL_H, 0.86, 0.62))
    new = np.clip(lum[..., None] * teal * 1.05, 0, 1)
    res = rgb * (1 - m) + new * m
    Image.fromarray((res * 255).astype("uint8")).save(os.path.join(OUT, out + "_b.webp"), "WEBP", quality=80, method=6)
    if preview:
        Image.fromarray((res * 255).astype("uint8")).resize((512, 512)).save(preview)
    print(out, "mask %.1f%%" % (mask.mean() * 100))
for out, spec in JOBS.items():
    if len(sys.argv) < 2 or out in sys.argv[1:]:
        run(out, spec, os.path.join(RB, "uni_%s.jpg" % out))
