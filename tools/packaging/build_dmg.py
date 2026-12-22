from __future__ import annotations

import argparse
import math
import os
import plistlib
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.packaging.notarization import signed_image_commands
from tools.packaging.release import ROOT, release_version
from tools.packaging.signing import (
    APP_BUNDLE, CODESIGN, IDENTITY_FILE, app_build_command, app_signing_command, local_signing_command as local_signing_command,
    signing_identity, verifying_command,
)

APP_NAME = "Freefall.app"
VOLUME_NAME = "Freefall"
SETUP_URL_KEY = "FreefallSetupURL"
ICON_SIZE = 128
WINDOW_SIZE = (660, 420)
FINDER_BARS_HEIGHT = 60
PIXELS_PER_POINT = 2
IMAGE_DPI = 144
BACKGROUND_COLOUR = (245, 243, 239)
LABEL_HEIGHT = 34
ICON_ROW_Y = (WINDOW_SIZE[1] - FINDER_BARS_HEIGHT - LABEL_HEIGHT) // 2
ICON_LOCATIONS = ((170, ICON_ROW_Y), (490, ICON_ROW_Y))
CLOUD_CLEARANCE = 18
CLOUD_BOX = (64, 44)
CLOUD_CIRCLES = ((17, 29, 13), (32, 20, 18), (48, 28, 14))
CLOUD_BASE = (17, 29, 48, 42)
CLOUD_GRADIENT = ((0.0, (255, 201, 143)), (0.55, (255, 138, 61)), (1.0, (245, 143, 176)))
CLOUD_OVERSAMPLE = 4
NOTARYTOOL = "/usr/bin/xcrun"
USAGE_STRINGS = {
    "NSMicrophoneUsageDescription": "Freefall listens to what you ask it to do. The audio is transcribed on this Mac, and goes to your provider only in a live conversation.",
    "NSAppleEventsUsageDescription": "Freefall asks your browser to go to the page you name, in the tab that is open.",
    "NSAccessibilityUsageDescription": "Freefall needs Accessibility to press and type for you on this Mac, only while a command runs.",
    "NSSpeechRecognitionUsageDescription": "Freefall transcribes your voice on this Mac.",
}
# The same questions in Spanish: macOS shows them in the language of the person's system.
USAGE_STRINGS_ES = {
    "NSMicrophoneUsageDescription": "Freefall escucha lo que le pedís. El audio se transcribe en esta Mac, y va a tu proveedor solo en una conversación en vivo.",
    "NSAppleEventsUsageDescription": "Freefall le pide a tu navegador que vaya a la página que nombrás, en la pestaña que está abierta.",
    "NSAccessibilityUsageDescription": "Freefall necesita Accesibilidad para apretar y escribir por vos en esta Mac, solo mientras corre un pedido.",
    "NSSpeechRecognitionUsageDescription": "Freefall transcribe tu voz en esta Mac.",
}


@dataclass(frozen=True)
class DmgTarget:
    settings: str
    dmg: str


@dataclass(frozen=True)
class CloudPlacement:
    centre: tuple[int, int]
    width_in_points: int
    opacity: float


CLOUD_PLACEMENTS = (
    CloudPlacement((330, 65), 150, 0.32),
    CloudPlacement((83, 46), 80, 0.24),
    CloudPlacement((585, 50), 64, 0.22),
    CloudPlacement((90, 312), 50, 0.26),
    CloudPlacement((565, 317), 100, 0.22),
)


def dmg_command(settings: str, dmg: str) -> list[str]:
    """Build the disk image with dmgbuild. Finder is never opened or scripted."""
    return [sys.executable, "-m", "dmgbuild", "-s", settings, VOLUME_NAME, dmg]


def image_commands(target: DmgTarget, identity: str | None, profile: str | None, folder: str) -> list[list[str]]:
    """Sign the disk image with the app identity, with optional notarization."""
    build = dmg_command(target.settings, target.dmg)
    if not identity:
        return [build]
    if profile:
        archive = os.path.join(folder, "Freefall.zip")
        return signed_image_commands(build, (identity, profile), (APP_BUNDLE, archive))
    return [build, [CODESIGN, "--force", "--timestamp", "--sign", identity, target.dmg],
            [CODESIGN, "--verify", "--strict", target.dmg]]


def command_plan(target: DmgTarget, identity: str | None, notary_profile: str | None) -> list[list[str]]:
    """List the build and signing commands for a dry run."""
    commands = [app_build_command(), app_signing_command(identity), verifying_command()]
    return commands + image_commands(target, identity, notary_profile, os.path.dirname(target.dmg))


def write_info_plist(plist_path: str, release: str, setup_url: str) -> None:
    """Put the release, the manifest address and the usage strings into the bundle's plist."""
    with open(plist_path, "rb") as file:
        info = plistlib.load(file)
    info["CFBundleShortVersionString"] = release
    info["CFBundleVersion"] = release
    info[SETUP_URL_KEY] = setup_url
    info.update(USAGE_STRINGS)
    info["CFBundleDevelopmentRegion"] = "en"
    info["CFBundleLocalizations"] = ["en", "es"]
    with open(plist_path, "wb") as file:
        plistlib.dump(info, file)
    resources = os.path.join(os.path.dirname(plist_path), "Resources")
    for language, strings in (("en", USAGE_STRINGS), ("es", USAGE_STRINGS_ES)):
        write_localized_strings(os.path.join(resources, f"{language}.lproj", "InfoPlist.strings"), strings)


def write_localized_strings(path: str, strings: dict[str, str]) -> None:
    """Write the questions macOS asks in one language, in the format it reads them from."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lines = [f'"{key}" = "{text.replace(chr(92), chr(92) * 2).replace(chr(34), chr(92) + chr(34))}";' for key, text in strings.items()]
    with open(path, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")


def draw_background(path: str) -> str:
    """Draw the window's paper with soft clouds, at double pixels so a Retina screen shows it sharp."""
    from PIL import Image

    size = (WINDOW_SIZE[0] * PIXELS_PER_POINT, WINDOW_SIZE[1] * PIXELS_PER_POINT)
    image = Image.new("RGB", size, BACKGROUND_COLOUR)
    for placement in CLOUD_PLACEMENTS:
        draw_cloud(image, placement)

    image.save(path, dpi=(IMAGE_DPI, IMAGE_DPI))
    return path


def draw_cloud(image: Image.Image, placement: CloudPlacement) -> None:
    """Composite a cloud with a smooth edge at the requested position."""
    left, top, right, _ = cloud_rectangle(placement)
    mark = cloud(round((right - left) * PIXELS_PER_POINT))
    fade = mark.getchannel("A").point([round(value * placement.opacity) for value in range(256)])

    image.paste(mark.convert("RGB"), (round(left * PIXELS_PER_POINT), round(top * PIXELS_PER_POINT)), fade)


def cloud_rectangle(placement: CloudPlacement) -> tuple[float, float, float, float]:
    """The box a placed cloud covers, in points."""
    width = placement.width_in_points
    height = width * CLOUD_BOX[1] / CLOUD_BOX[0]
    centre_x, centre_y = placement.centre

    return (centre_x - width / 2, centre_y - height / 2, centre_x + width / 2, centre_y + height / 2)


def icon_clear_rectangles() -> tuple[tuple[int, int, int, int], ...]:
    """The two icon boxes with their label and the margin the clouds keep clear, in points."""
    half = ICON_SIZE // 2
    rectangles = []
    for centre_x, centre_y in ICON_LOCATIONS:
        rectangles.append((centre_x - half - CLOUD_CLEARANCE, centre_y - half - CLOUD_CLEARANCE,
                           centre_x + half + CLOUD_CLEARANCE, centre_y + half + LABEL_HEIGHT + CLOUD_CLEARANCE))

    return tuple(rectangles)


def cloud(width_in_pixels: int) -> Image.Image:
    """The brand cloud in its gradient, `width_in_pixels` wide and transparent around it."""
    mask = cloud_mask(width_in_pixels)
    image = cloud_gradient(mask.size).convert("RGBA")
    image.putalpha(mask)

    return image


def cloud_mask(width_in_pixels: int) -> Image.Image:
    """The brand cloud's silhouette as coverage, supersampled and reduced so its curves have no steps."""
    from PIL import Image, ImageDraw

    height_in_pixels = round(width_in_pixels * CLOUD_BOX[1] / CLOUD_BOX[0])
    scale = max(1, math.ceil(width_in_pixels * CLOUD_OVERSAMPLE / CLOUD_BOX[0]))

    mask = Image.new("L", (CLOUD_BOX[0] * scale + 1, CLOUD_BOX[1] * scale + 1), 0)
    painter = ImageDraw.Draw(mask)
    for centre_x, centre_y, radius in CLOUD_CIRCLES:
        painter.ellipse(((centre_x - radius) * scale, (centre_y - radius) * scale,
                         (centre_x + radius) * scale, (centre_y + radius) * scale), fill=255)
    painter.rectangle(tuple(coordinate * scale for coordinate in CLOUD_BASE), fill=255)

    return mask.resize((width_in_pixels, height_in_pixels), Image.LANCZOS)


def cloud_gradient(size: tuple[int, int]) -> Image.Image:
    """The brand's warm gradient, from the top left corner to the bottom right one."""
    from PIL import Image

    down = Image.linear_gradient("L").resize(size, Image.LANCZOS)
    across = Image.linear_gradient("L").transpose(Image.ROTATE_90).resize(size, Image.LANCZOS)
    position = Image.blend(down, across, 0.5)

    return Image.merge("RGB", [position.point(_gradient_lookup(band)) for band in range(3)])


def _gradient_lookup(band: int) -> list[int]:
    stops = [stop for stop, _ in CLOUD_GRADIENT]
    colours = [colour[band] for _, colour in CLOUD_GRADIENT]
    table = []
    for step in range(256):
        position = step / 255
        upper = next(index for index in range(1, len(stops)) if position <= stops[index])
        span = stops[upper] - stops[upper - 1]
        weight = (position - stops[upper - 1]) / span
        table.append(round(colours[upper - 1] + (colours[upper] - colours[upper - 1]) * weight))

    return table


def dmg_settings(app: str, background: str) -> str:
    """The dmgbuild settings file: the window, the background, the icon and its two places."""
    rows = [
        f"app = {app!r}",
        f"background = {background!r}",
        f"volume_name = {VOLUME_NAME!r}",
        f"icon_size = {ICON_SIZE}",
        f"window_rect = ((200, 120), {WINDOW_SIZE})",
        "default_view = 'icon-view'",
        "files = [app]",
        "symlinks = {'Applications': '/Applications'}",
        f"icon_locations = {{{APP_NAME!r}: {ICON_LOCATIONS[0]}, 'Applications': {ICON_LOCATIONS[1]}}}",
    ]
    return "\n".join(rows) + "\n"


def write_dmg_settings(path: str, app: str, background: str) -> str:
    """Write the dmgbuild settings file and return its path."""
    with open(path, "w", encoding="utf-8") as file:
        file.write(dmg_settings(app, background))
    return path


def _run(command: Sequence[str], run=subprocess.run) -> None:
    run(list(command), check=True, cwd=ROOT)


def main(argv: Sequence[str] | None = None, *, identity_file: Path = IDENTITY_FILE) -> int:
    """Build the disk image with the selected signing configuration."""
    parser = argparse.ArgumentParser(prog="python tools/packaging/build_dmg.py",
                                     description="Build, sign and notarize the release disk image.")
    parser.add_argument("--release", default=release_version())
    parser.add_argument("--setup-url", default=os.environ.get("FREEFALL_SETUP_URL"),
                        help="address the app reads manifest.json from (or FREEFALL_SETUP_URL)")
    parser.add_argument("--out", default=os.path.join(ROOT, "dist"))
    parser.add_argument("--dry-run", action="store_true", help="print every command and run none")
    arguments = parser.parse_args(argv)

    if not arguments.setup_url:
        print("a setup address is needed: --setup-url or FREEFALL_SETUP_URL", file=sys.stderr)
        return 1

    identity = signing_identity(os.environ, identity_file)
    notary_profile = os.environ.get("FREEFALL_NOTARY_PROFILE")
    if notary_profile and not identity:
        parser.error("Notarization requires a signing identity")
    out = Path(arguments.out).absolute()
    target = DmgTarget(str(out / "dmg-settings.py"), str(out / f"Freefall-{arguments.release}.dmg"))

    if arguments.dry_run:
        for command in command_plan(target, identity, notary_profile):
            print(shlex.join(command))
        return 0

    out.mkdir(parents=True, exist_ok=True)
    _run(app_build_command())
    write_info_plist(os.path.join(APP_BUNDLE, "Contents", "Info.plist"),
                     arguments.release, arguments.setup_url)
    _run(app_signing_command(identity))
    _run(verifying_command())
    background = draw_background(str(out / "background.png"))
    write_dmg_settings(target.settings, APP_BUNDLE, background)
    with tempfile.TemporaryDirectory() as folder:
        for command in image_commands(target, identity, notary_profile, folder):
            _run(command)

    print(f"dmg      {target.dmg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
