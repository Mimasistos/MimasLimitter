"""MimasLimitter logo: Satürn'ün uydusu Mimas, Herschel krateri ve bir 'sınır halkası'."""
import math

from PIL import Image, ImageDraw, ImageFilter

ICE = (98, 214, 232)
AMBER = (245, 166, 91)


def draw_mimas(size, ring=True):
    S = size * 4
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy, R = S * 0.5, S * 0.5, S * (0.34 if ring else 0.46)

    def ring_box(scale=1.0):
        w, h = S * 0.47 * scale, S * 0.15 * scale
        return [cx - w, cy - h + S * 0.04, cx + w, cy + h + S * 0.04]

    if ring:  # halkanın arka yarısı (gezegenin arkasında kalır)
        d.arc(ring_box(), 180, 360, fill=ICE + (110,), width=max(1, int(S * 0.035)))

    # küre: sol üstten ışık alan radyal gradyan
    steps = 48
    for k in range(steps):
        t = k / (steps - 1)
        r = R * (1 - t * 0.92)
        ox, oy = -R * 0.32 * t, -R * 0.34 * t
        c0, c1 = (44, 52, 64), (214, 222, 230)
        col = tuple(int(c0[i] + (c1[i] - c0[i]) * t ** 1.4) for i in range(3))
        d.ellipse([cx + ox - r, cy + oy - r, cx + ox + r, cy + oy + r], fill=col + (255,))

    # Herschel krateri
    kx, ky, kr = cx + R * 0.36, cy - R * 0.18, R * 0.36
    d.ellipse([kx - kr, ky - kr, kx + kr, ky + kr], fill=(70, 80, 94, 255))
    d.arc([kx - kr, ky - kr, kx + kr, ky + kr], 110, 290, fill=(150, 160, 172, 255), width=max(1, int(S * 0.018)))
    d.arc([kx - kr, ky - kr, kx + kr, ky + kr], 290, 110, fill=(232, 238, 244, 255), width=max(1, int(S * 0.014)))
    pr = kr * 0.18
    d.ellipse([kx - pr, ky - pr, kx + pr, ky + pr], fill=(196, 204, 214, 255))
    # küçük kraterler
    for fx, fy, fr in ((-0.42, 0.30, 0.10), (-0.05, 0.55, 0.07), (-0.55, -0.15, 0.06), (0.25, 0.42, 0.05)):
        x, y, r = cx + R * fx, cy + R * fy, R * fr
        d.ellipse([x - r, y - r, x + r, y + r], fill=(92, 102, 116, 255))

    # gece tarafı gölgesi
    shade = Image.new("L", (S, S), 0)
    sd = ImageDraw.Draw(shade)
    sd.ellipse([cx - R, cy - R, cx + R, cy + R], fill=255)
    sd.ellipse([cx - R * 1.25 - R * 0.45, cy - R * 1.25 - R * 0.45,
                cx + R * 1.25 - R * 0.45, cy + R * 1.25 - R * 0.45], fill=0)
    shade = shade.filter(ImageFilter.GaussianBlur(S * 0.03))
    dark = Image.new("RGBA", (S, S), (8, 10, 14, 150))
    im.paste(dark, (0, 0), shade)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse([cx - R, cy - R, cx + R, cy + R], fill=255)
    a = im.getchannel("A")
    im.putalpha(Image.composite(a, Image.new("L", (S, S), 0), mask) if not ring else a)

    if ring:  # halkanın ön yarısı + amber "sınır" işareti
        d = ImageDraw.Draw(im)
        d.arc(ring_box(), 0, 180, fill=ICE + (255,), width=max(1, int(S * 0.045)))
        ang = math.radians(28)
        w, h = S * 0.47, S * 0.15
        mx, my = cx + w * math.cos(ang), cy + S * 0.04 + h * math.sin(ang)
        mr = S * 0.045
        d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=AMBER + (255,))

    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "app.ico"
    big = draw_mimas(256)
    extra = [draw_mimas(16, ring=False), draw_mimas(24, ring=False)] + [draw_mimas(n) for n in (32, 48, 64, 128)]
    big.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
             append_images=extra)
    big.save(out.rsplit(".", 1)[0] + ".png")
    print("ok", out)
