"""Derleme görselleri: app.ico ve kurulum sihirbazı görselleri (wizard.bmp, wizard_small.bmp)."""
import os
import random
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from mimas_art import draw_mimas  # noqa: E402

BG_TOP, BG_BOT = (10, 13, 18), (24, 33, 46)


def gradient(w, h):
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(BG_TOP[i] + (BG_BOT[i] - BG_TOP[i]) * t) for i in range(3)))
    return im


def wizard(w, h, scale):
    im = gradient(w, h).convert("RGBA")
    d = ImageDraw.Draw(im)
    rnd = random.Random(7)
    for _ in range(int(70 * scale)):
        x, y = rnd.randrange(w), rnd.randrange(h)
        b = rnd.randrange(90, 220)
        r = rnd.choice((0, 0, 0, 1)) * scale
        d.ellipse([x - r, y - r, x + r, y + r], fill=(b, b, min(255, b + 20), 255))
    logo = draw_mimas(int(w * 0.92))
    im.alpha_composite(logo, (int(w * 0.04), int(h * 0.30)))
    d.line([(w * 0.15, h * 0.82), (w * 0.85, h * 0.82)], fill=(98, 214, 232, 255), width=max(1, int(2 * scale)))
    return im.convert("RGB")


def main():
    big = draw_mimas(256)
    extra = [draw_mimas(16, ring=False), draw_mimas(24, ring=False)] + [draw_mimas(n) for n in (32, 48, 64, 128)]
    big.save(os.path.join(HERE, "app.ico"), sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)],
             append_images=extra)
    big.save(os.path.join(HERE, "app.png"))
    for scale, suffix in ((1, ""), (2, "@2x")):
        wizard(164 * scale, 314 * scale, scale).save(os.path.join(HERE, f"wizard{suffix}.bmp"))
        small = Image.new("RGB", (55 * scale, 55 * scale), (255, 255, 255))
        small.paste(draw_mimas(55 * scale), (0, 0), draw_mimas(55 * scale))
        small.save(os.path.join(HERE, f"wizard_small{suffix}.bmp"))
    print("ok")


if __name__ == "__main__":
    main()
