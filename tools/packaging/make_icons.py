from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BOX = (64.0, 44.0)
CIRCLES = ((17.0, 29.0, 13.0), (32.0, 20.0, 18.0), (48.0, 28.0, 14.0))     # centre x, centre y, radius
BASE = (17.0, 29.0, 48.0, 42.0)                                             # the flat bottom between the outer circles
GRADIENT = ((0.0, (255, 201, 143)), (0.55, (255, 138, 61)), (1.0, (245, 143, 176)))
OVERSAMPLE = 4
ICON_SIZES = (16, 32, 128, 256, 512)


def cloud_mask(width: int) -> Image.Image:
    """The cloud as coverage (0 to 255), `width` pixels wide, drawn large and reduced."""
    scale = width * OVERSAMPLE / BOX[0]
    size = (round(BOX[0] * scale), round(BOX[1] * scale))
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    for x, y, r in CIRCLES:
        draw.ellipse(((x - r) * scale, (y - r) * scale, (x + r) * scale, (y + r) * scale), fill=255)
    draw.rectangle(tuple(v * scale for v in BASE), fill=255)
    return mask.resize((width, round(width * BOX[1] / BOX[0])), Image.LANCZOS)


def gradient(size: tuple, stops=GRADIENT) -> Image.Image:
    """The warm gradient, from the top left corner to the bottom right one."""
    width, height = size
    across = np.linspace(0.0, 1.0, width)[None, :]
    down = np.linspace(0.0, 1.0, height)[:, None]
    position = (across + down) / 2.0
    positions = [stop for stop, _ in stops]
    bands = [np.interp(position, positions, [colour[band] for _, colour in stops]) for band in range(3)]
    return Image.fromarray(np.stack(bands, axis=-1).round().astype(np.uint8), "RGB")


def cloud(width: int, colour: tuple | None = None) -> Image.Image:
    """The cloud on a clear background: in one colour (a template image), or in the gradient."""
    mask = cloud_mask(width)
    fill = Image.new("RGB", mask.size, colour) if colour is not None else gradient(mask.size)
    out = fill.convert("RGBA")
    out.putalpha(mask)
    return out


def app_icon(size: int = 1024) -> Image.Image:
    """The app's icon on the system's grid: a rounded square of 824 in a canvas of 1024, with its
    own soft shadow, and the cloud a little above the middle."""
    k = size / 1024
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    plate = (round(100 * k), round(100 * k), round(924 * k), round(924 * k))
    radius = round(186 * k)
    shadow = Image.new("L", (size, size), 0)
    ImageDraw.Draw(shadow).rounded_rectangle((plate[0], plate[1] + round(14 * k), plate[2], plate[3] + round(14 * k)), radius, fill=90)
    canvas.paste((40, 28, 18, 255), mask=shadow.filter(ImageFilter.GaussianBlur(22 * k)))
    shape = Image.new("L", (size * 2, size * 2), 0)
    ImageDraw.Draw(shape).rounded_rectangle(tuple(v * 2 for v in plate), radius * 2, fill=255)
    shape = shape.resize((size, size), Image.LANCZOS)
    face = Image.new("RGB", (size, size))
    ImageDraw.Draw(face).rectangle((0, 0, size, size), fill=(250, 247, 244))
    shade = Image.linear_gradient("L").resize((size, size)).point(lambda v: round(v * 0.07))          # a little darker towards the bottom
    face = Image.composite(Image.new("RGB", (size, size), (120, 90, 60)), face, shade)
    glow = Image.new("L", (size, size), 0)
    ImageDraw.Draw(glow).ellipse((round(250 * k), round(300 * k), round(774 * k), round(760 * k)), fill=70)
    face = Image.composite(Image.new("RGB", (size, size), (255, 170, 110)), face, glow.filter(ImageFilter.GaussianBlur(90 * k)))
    canvas.paste(face, mask=shape)
    mark = cloud(round(520 * k))
    under = Image.new("L", (size, size), 0)
    spot = (round((size - mark.width) / 2), round(size / 2 - mark.height / 2 - 6 * k))
    under.paste(mark.getchannel("A").point(lambda v: round(v * 0.30)), (spot[0], spot[1] + round(18 * k)))
    canvas.paste((200, 90, 30, 255), mask=Image.composite(under.filter(ImageFilter.GaussianBlur(20 * k)), Image.new("L", (size, size), 0), shape))
    canvas.alpha_composite(mark, spot)
    return canvas


def write_icns(path: str) -> None:
    """The .icns the system wants, through its own `iconutil`."""
    big = app_icon(1024)
    with tempfile.TemporaryDirectory() as tmp:
        folder = os.path.join(tmp, "AppIcon.iconset")
        os.makedirs(folder)
        for points in ICON_SIZES:
            for scale in (1, 2):
                name = f"icon_{points}x{points}{'@2x' if scale == 2 else ''}.png"
                big.resize((points * scale, points * scale), Image.LANCZOS).save(os.path.join(folder, name))
        subprocess.run(["/usr/bin/iconutil", "-c", "icns", folder, "-o", path], check=True)


def write_all(out: str) -> list[str]:
    os.makedirs(out, exist_ok=True)
    made = []
    write_icns(os.path.join(out, "AppIcon.icns"))
    made.append("AppIcon.icns")
    app_icon(1024).save(os.path.join(out, "AppIcon.png"))
    made.append("AppIcon.png")
    for scale, suffix in ((1, ""), (2, "@2x"), (3, "@3x")):                   # 20 points wide: it sits in a menu bar 22 high
        cloud(20 * scale, (0, 0, 0)).save(os.path.join(out, f"MenuCloudTemplate{suffix}.png"))
        made.append(f"MenuCloudTemplate{suffix}.png")
    for scale, suffix in ((1, ""), (2, "@2x")):
        cloud(20 * scale).save(os.path.join(out, f"MenuCloudActive{suffix}.png"))
        made.append(f"MenuCloudActive{suffix}.png")
    return made


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "clients", "macos", "Resources"))
    a = ap.parse_args()
    if shutil.which("iconutil") is None and not os.path.exists("/usr/bin/iconutil"):
        raise SystemExit("iconutil is not on this machine: the .icns cannot be made here")
    for name in write_all(a.out):
        print("wrote", os.path.join(a.out, name))
