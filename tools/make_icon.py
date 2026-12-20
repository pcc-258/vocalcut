#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regenerate the app / extension icons (run with the project venv)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
S = 1024  # supersampled canvas


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return mask


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def gradient_tile(size: int) -> Image.Image:
    # horizontal coral gradient + a soft vertical darkening for depth
    left = np.array([255, 61, 104], dtype=np.float32)
    right = np.array([255, 139, 77], dtype=np.float32)
    xs = np.linspace(0, 1, size, dtype=np.float32)[None, :, None]
    ys = np.linspace(0, 1, size, dtype=np.float32)[:, None, None]
    rgb = left[None, None, :] * (1 - xs) + right[None, None, :] * xs
    rgb = rgb * (1.0 - 0.12 * ys)
    # warm highlight from the top-left
    glow = np.clip(1.0 - np.sqrt((xs - 0.22) ** 2 + (ys - 0.18) ** 2) / 0.62, 0, 1) ** 2
    rgb = rgb + glow * np.array([26, 16, 8], dtype=np.float32)
    arr = np.clip(rgb, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB").convert("RGBA")


def make_icon() -> Image.Image:
    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    tile = gradient_tile(S).convert("RGBA")
    canvas.paste(tile, (0, 0), rounded_mask(S, 232))

    # subtle inner rim
    rim = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(rim).rounded_rectangle([28, 28, S - 29, S - 29], radius=208, outline=(255, 255, 255, 46), width=7)
    canvas = Image.alpha_composite(canvas, rim)
    # soft diagonal sheen near the top-left
    sheen = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(sheen).ellipse([-360, -520, 760, 300], fill=(255, 255, 255, 22))
    sheen = sheen.filter(ImageFilter.GaussianBlur(40))
    sheen.putalpha(Image.composite(sheen.getchannel("A"), Image.new("L", (S, S), 0), rounded_mask(S, 232)))
    canvas = Image.alpha_composite(canvas, sheen)

    # ---- microphone shapes (all drawn on separate layers so we can add a shadow)
    mic = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(mic)
    cx = S // 2
    white = (255, 250, 252, 255)
    # capsule
    d.rounded_rectangle([cx - 128, 212, cx + 128, 628], radius=128, fill=white)
    # soft pink shade on the capsule bottom-right
    capsule = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(capsule).rounded_rectangle([cx - 128, 212, cx + 128, 628], radius=128, fill=(255, 255, 255, 255))
    shade = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(shade).ellipse([cx - 30, 420, cx + 300, 800], fill=(255, 110, 135, 44))
    shade = shade.filter(ImageFilter.GaussianBlur(50))
    shade.putalpha(Image.composite(shade.getchannel("A"), Image.new("L", (S, S), 0), capsule.getchannel("A")))
    mic = Image.alpha_composite(mic, shade)
    d = ImageDraw.Draw(mic)

    # U-shaped cradle
    arc_box = [cx - 222, 238, cx + 222, 678]
    d.arc(arc_box, start=4, end=176, fill=white, width=46)
    # rounded caps for the cradle
    for sx in (cx - 221, cx + 221):
        d.ellipse([sx - 23, 463 - 23, sx + 23, 463 + 23], fill=white)
    # stem and base
    d.rounded_rectangle([cx - 24, 664, cx + 24, 798], radius=24, fill=white)
    d.rounded_rectangle([cx - 138, 778, cx + 138, 836], radius=29, fill=white)

    # grille lines (only visible at larger sizes)
    for yy in (318, 376, 434):
        d.rounded_rectangle([cx - 74, yy, cx + 74, yy + 10], radius=5, fill=(255, 122, 140, 72))

    # ---- cyan voice-wave accent bars on the left and right
    bars = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bars)
    for x, h, alpha in ((142, 96, 205), (190, 184, 240), (238, 130, 190), (786, 130, 190), (834, 184, 240), (882, 96, 205)):
        y0 = 470 - h // 2
        bd.rounded_rectangle([x - 13, y0, x + 13, y0 + h], radius=13, fill=(255, 255, 255, alpha))
    bars = bars.filter(ImageFilter.GaussianBlur(0.5))
    # make sure bars stay inside the rounded tile
    bars.putalpha(Image.composite(bars.getchannel("A"), Image.new("L", (S, S), 0), rounded_mask(S, 232)))

    # ---- tiny cyan sparkle at the top-right
    spark = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(spark)
    sx, sy, r = 818, 222, 44
    sd.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(180, 250, 255, 235))
    sd.ellipse([sx - 15, sy - 15, sx + 15, sy + 15], fill=(255, 255, 255, 255))
    glow = spark.filter(ImageFilter.GaussianBlur(22))
    glow.putalpha(Image.composite(glow.getchannel("A"), Image.new("L", (S, S), 0), rounded_mask(S, 232)))

    # shadow under the microphone
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sdw = ImageDraw.Draw(shadow)
    sdw.rounded_rectangle([cx - 128 + 6, 212 + 22, cx + 128 + 6, 628 + 22], radius=128, fill=(72, 6, 26, 120))
    sdw.arc([cx - 222 + 6, 238 + 22, cx + 222 + 6, 678 + 22], start=4, end=176, fill=(72, 6, 26, 120), width=46)
    sdw.rounded_rectangle([cx - 24 + 6, 664 + 22, cx + 24 + 6, 798 + 22], radius=24, fill=(72, 6, 26, 120))
    sdw.rounded_rectangle([cx - 138 + 6, 778 + 22, cx + 138 + 6, 836 + 22], radius=29, fill=(72, 6, 26, 120))
    shadow = shadow.filter(ImageFilter.GaussianBlur(16))
    shadow.putalpha(Image.composite(shadow.getchannel("A"), Image.new("L", (S, S), 0), rounded_mask(S, 232)))

    canvas = Image.alpha_composite(canvas, bars)
    canvas = Image.alpha_composite(canvas, shadow)
    canvas = Image.alpha_composite(canvas, mic)
    canvas = Image.alpha_composite(canvas, glow)
    canvas = Image.alpha_composite(canvas, spark)
    return canvas


def main() -> None:
    canvas = make_icon()
    assets = ROOT / "assets"
    ext_icons = ROOT / "extension" / "icons"
    web = ROOT / "web"
    for folder in (assets, ext_icons, web):
        folder.mkdir(parents=True, exist_ok=True)

    big = canvas.resize((512, 512), Image.Resampling.LANCZOS)
    big.save(assets / "app.png")
    big.resize((256, 256), Image.Resampling.LANCZOS).save(web / "icon.png")
    canvas.save(assets / "app.ico", format="ICO",
                sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)])
    for size in (16, 32, 48, 128):
        canvas.resize((size, size), Image.Resampling.LANCZOS).save(ext_icons / f"icon{size}.png")
    print("icons written to", assets, ext_icons, web)


if __name__ == "__main__":
    main()
