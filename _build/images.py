# -*- coding: utf-8 -*-
"""Make the smaller picture sizes and social sharing images from the page pictures.

Usage:  python3 _build/images.py      (needs Pillow: pip install Pillow)

For every 4:3 picture in assets/img/photos/ it writes:
  - assets/img/photos/<name>-480.webp and <name>-800.webp: smaller copies that phones and
    narrow screens download instead of the full 1168px picture (build.py adds them as srcset)
  - assets/img/og/<name>.jpg: a 1200x630 crop used as the page's share image on Facebook,
    WhatsApp, LinkedIn and X (build.py uses it as og:image for pages that show that picture)

Run it after adding or replacing a picture, then run build.py. Existing files are overwritten.
build.py works without these files: it simply leaves out srcset or uses the default share image.
"""
import os
import sys

try:
    from PIL import Image
except ImportError:
    sys.exit("This script needs Pillow: pip install Pillow")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PHOTOS = os.path.join(ROOT, "assets", "img", "photos")
OG = os.path.join(ROOT, "assets", "img", "og")
WIDTHS = (480, 800)
OG_SIZE = (1200, 630)


def is_variant(name):
    stem = os.path.splitext(name)[0]
    return any(stem.endswith("-%d" % w) for w in WIDTHS)


def main():
    os.makedirs(OG, exist_ok=True)
    count = 0
    for name in sorted(os.listdir(PHOTOS)):
        if not name.endswith(".webp") or is_variant(name):
            continue
        stem = os.path.splitext(name)[0]
        with Image.open(os.path.join(PHOTOS, name)) as im:
            im = im.convert("RGB")
            for w in WIDTHS:
                h = round(im.height * w / im.width)
                im.resize((w, h), Image.LANCZOS).save(os.path.join(PHOTOS, "%s-%d.webp" % (stem, w)), "WEBP", quality=80, method=6)
            # Share image: scale to 1200 wide, then crop the middle to 1200x630
            scale = max(OG_SIZE[0] / im.width, OG_SIZE[1] / im.height)
            big = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
            left = (big.width - OG_SIZE[0]) // 2
            top = (big.height - OG_SIZE[1]) // 2
            big.crop((left, top, left + OG_SIZE[0], top + OG_SIZE[1])).save(
                os.path.join(OG, stem + ".jpg"), "JPEG", quality=82, optimize=True, progressive=True)
        count += 1
    print("Made sizes and share images for %d pictures" % count)


if __name__ == "__main__":
    main()
