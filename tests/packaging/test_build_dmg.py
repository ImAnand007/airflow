import plistlib
import shlex

import pytest

from tools.packaging import build_dmg


def test_without_the_two_variables_the_plan_signs_for_this_mac_only_and_notarizes_nothing(tmp_path):
    target = build_dmg.DmgTarget(str(tmp_path / "s.py"), str(tmp_path / "Freefall.dmg"))
    plan = build_dmg.command_plan(target, None, None)
    flat = " ".join(shlex.join(command) for command in plan)

    assert "notarytool" not in flat and "stapler" not in flat and "--options" not in flat
    assert plan[0] == build_dmg.app_build_command()
    assert plan[1] == build_dmg.local_signing_command() and plan[1][-3:-1] == ["--sign", "-"]
    assert "dmgbuild" in shlex.join(plan[-1])


def test_the_signature_is_checked_after_the_property_list_is_written_and_before_the_image(tmp_path):
    target = build_dmg.DmgTarget(str(tmp_path / "s.py"), str(tmp_path / "Freefall.dmg"))

    for identity in (None, "Developer ID Application: Example (TEAM)"):
        plan = build_dmg.command_plan(target, identity, None)
        checked = plan.index(build_dmg.verifying_command())
        signed = max(index for index, command in enumerate(plan)
                     if command[0] == build_dmg.CODESIGN and "--sign" in command and command[-1] == build_dmg.APP_BUNDLE)

        assert signed < checked < next(index for index, command in enumerate(plan) if "dmgbuild" in command)


def test_with_the_two_variables_the_plan_signs_and_notarizes(tmp_path):
    target = build_dmg.DmgTarget(str(tmp_path / "s.py"), str(tmp_path / "Freefall.dmg"))
    plan = build_dmg.command_plan(target, "Developer ID Application: Example (TEAM)", "freefall-notary")

    signing = next(command for command in plan if command[0] == build_dmg.CODESIGN)
    assert "--options" in signing and "runtime" in signing
    assert "--entitlements" in signing
    assert signing[signing.index("--entitlements") + 1].endswith("app.entitlements")

    notary = [command for command in plan if command[0] == build_dmg.NOTARYTOOL]
    assert notary[-2][1:3] == ["notarytool", "submit"] and "freefall-notary" in notary[-2]
    assert notary[-1][1:3] == ["stapler", "staple"]


def test_the_info_plist_gets_the_release_the_url_and_the_usage_strings(tmp_path):
    plist = tmp_path / "Info.plist"
    with open(plist, "wb") as file:
        plistlib.dump({"CFBundleName": "Freefall", "CFBundleShortVersionString": "0.1.0"}, file)

    build_dmg.write_info_plist(str(plist), "0.2.0", "https://example.org/freefall/manifest.json")

    info = plistlib.load(open(plist, "rb"))
    assert info["CFBundleShortVersionString"] == "0.2.0" and info["CFBundleVersion"] == "0.2.0"
    assert info["FreefallSetupURL"] == "https://example.org/freefall/manifest.json"
    for key in ("NSMicrophoneUsageDescription", "NSAppleEventsUsageDescription", "NSAccessibilityUsageDescription"):
        assert key in info and info[key] and "Freefall" in info[key]


def test_the_background_is_a_light_png_at_double_pixels_for_a_retina_screen(tmp_path):
    from PIL import Image

    path = build_dmg.draw_background(str(tmp_path / "background.png"))

    with Image.open(path) as image:
        assert image.format == "PNG"
        assert image.size == (build_dmg.WINDOW_SIZE[0] * build_dmg.PIXELS_PER_POINT,
                              build_dmg.WINDOW_SIZE[1] * build_dmg.PIXELS_PER_POINT)
        assert image.info["dpi"] == pytest.approx((build_dmg.IMAGE_DPI, build_dmg.IMAGE_DPI), abs=0.5)
        assert image.getpixel((0, 0)) == build_dmg.BACKGROUND_COLOUR


def test_the_background_carries_a_cloud_above_the_icons(tmp_path):
    from PIL import Image

    path = build_dmg.draw_background(str(tmp_path / "background.png"))
    centre_x, centre_y = build_dmg.CLOUD_PLACEMENTS[0].centre

    with Image.open(path) as image:
        pixel = image.getpixel((centre_x * build_dmg.PIXELS_PER_POINT, centre_y * build_dmg.PIXELS_PER_POINT))

    assert pixel != build_dmg.BACKGROUND_COLOUR


def test_the_background_has_no_text_so_every_pixel_stays_warm(tmp_path):
    from PIL import Image, ImageChops

    path = build_dmg.draw_background(str(tmp_path / "background.png"))

    with Image.open(path) as image:
        red, _, blue = image.convert("RGB").split()

    assert ImageChops.subtract(red, blue).getextrema()[0] > 0


def test_two_builds_give_the_same_background(tmp_path):
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"

    build_dmg.draw_background(str(first))
    build_dmg.draw_background(str(second))

    assert first.read_bytes() == second.read_bytes()


def test_the_composition_uses_four_or_five_clouds_of_different_sizes():
    widths = sorted(placement.width_in_points for placement in build_dmg.CLOUD_PLACEMENTS)

    assert 4 <= len(widths) <= 5
    assert all(later >= earlier * 1.25 for earlier, later in zip(widths, widths[1:]))


def test_every_cloud_is_soft_between_twenty_and_forty_five_percent():
    for placement in build_dmg.CLOUD_PLACEMENTS:
        assert 0.20 <= placement.opacity <= 0.45


def test_no_cloud_sits_behind_an_icon_or_its_label():
    clear_rectangles = build_dmg.icon_clear_rectangles()

    for placement in build_dmg.CLOUD_PLACEMENTS:
        left, top, right, bottom = build_dmg.cloud_rectangle(placement)
        for clear_left, clear_top, clear_right, clear_bottom in clear_rectangles:
            assert right <= clear_left or left >= clear_right or bottom <= clear_top or top >= clear_bottom


def test_icons_and_labels_are_centered_between_the_finder_bars() -> None:
    width, height = build_dmg.WINDOW_SIZE
    visible_height = height - build_dmg.FINDER_BARS_HEIGHT
    (app_x, app_y), (applications_x, applications_y) = build_dmg.ICON_LOCATIONS
    assert app_x + applications_x == width
    assert app_y == applications_y
    assert 2 * app_y + build_dmg.LABEL_HEIGHT == visible_height


def test_every_cloud_stays_inside_the_visible_window() -> None:
    width, height = build_dmg.WINDOW_SIZE

    for placement in build_dmg.CLOUD_PLACEMENTS:
        left, top, right, bottom = build_dmg.cloud_rectangle(placement)
        assert 0 <= left and right <= width
        assert 0 <= top and bottom <= height - build_dmg.FINDER_BARS_HEIGHT


def test_the_cloud_mask_is_not_empty():
    mask = build_dmg.cloud_mask(128)

    assert mask.getbbox() is not None
    assert mask.getpixel((mask.width // 2, mask.height // 2)) == 255


def test_the_cloud_mask_is_symmetric_above_the_side_circles():
    dome = min(centre_y - radius for _, centre_y, radius in build_dmg.CLOUD_CIRCLES)
    nearest_side_circle = sorted(centre_y - radius for _, centre_y, radius in build_dmg.CLOUD_CIRCLES)[1]

    for width in (128, 236, 472):
        mask = build_dmg.cloud_mask(width)
        scale = mask.width / build_dmg.CLOUD_BOX[0]
        for row in range(round(dome * scale) + 2, round(nearest_side_circle * scale) - 2):
            lit = [x for x in range(mask.width) if mask.getpixel((x, row)) > 127]
            assert lit and min(lit) + max(lit) == mask.width - 1


def test_the_cloud_mask_stays_inside_its_box():
    widths = {placement.width_in_points * build_dmg.PIXELS_PER_POINT for placement in build_dmg.CLOUD_PLACEMENTS}

    for width in sorted(widths):
        mask = build_dmg.cloud_mask(width)
        scale = mask.width / build_dmg.CLOUD_BOX[0]
        solid = mask.point(lambda coverage: 255 if coverage > 127 else 0).getbbox()
        expected = tuple(round(value * scale) for value in (4, 2, 62, 42))

        assert mask.getpixel((0, 0)) == 0
        assert mask.getpixel((mask.width - 1, 0)) == 0
        assert all(abs(edge - bound) <= 1 for edge, bound in zip(solid, expected))


def test_the_cloud_paints_the_brand_gradient():
    gradient = build_dmg.cloud_gradient((64, 64))

    assert gradient.getpixel((0, 0)) == pytest.approx((255, 201, 143), abs=4)
    assert gradient.getpixel((63, 63)) == pytest.approx((245, 143, 176), abs=4)


def test_the_cloud_is_transparent_around_the_silhouette():
    mark = build_dmg.cloud(128)

    assert mark.getpixel((0, 0))[3] == 0
    assert mark.getpixel((mark.width // 2, mark.height - 20))[3] == 255


def test_the_dmg_settings_place_the_app_and_an_applications_link(tmp_path):
    content = build_dmg.dmg_settings("/elsewhere/Freefall.app", "/elsewhere/background.png")

    assert "files = [app]" in content
    assert "'Applications': '/Applications'" in content
    assert "icon_locations" in content and "Freefall.app" in content
    assert "background" in content and "icon_size" in content
    assert f"volume_name = {build_dmg.VOLUME_NAME!r}" in content


def test_the_dry_run_prints_every_command_and_creates_no_image(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("FREEFALL_SIGN_IDENTITY", raising=False)
    monkeypatch.delenv("FREEFALL_NOTARY_PROFILE", raising=False)

    code = build_dmg.main(["--dry-run", "--setup-url", "https://example.org/freefall/", "--out", str(tmp_path)],
                          identity_file=tmp_path / "no-local-identity")

    output = capsys.readouterr().out
    assert code == 0 and "dmgbuild" in output
    assert "codesign --force --sign - " in output and "--options runtime" not in output      # signed for this Mac only
    assert "Freefall-0.2.0.dmg" in output
    assert not list(tmp_path.glob("*.dmg"))


def test_the_dry_run_signs_when_an_identity_is_given(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FREEFALL_SIGN_IDENTITY", "Developer ID Application: Example (TEAM)")

    code = build_dmg.main(["--dry-run", "--setup-url", "https://example.org/freefall/", "--out", str(tmp_path)],
                          identity_file=tmp_path / "no-local-identity")

    output = capsys.readouterr().out
    assert code == 0 and "codesign" in output and "--options runtime" in output


def test_a_build_without_a_setup_address_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("FREEFALL_SETUP_URL", raising=False)

    code = build_dmg.main(["--dry-run", "--out", str(tmp_path)])

    assert code == 1 and "setup address" in capsys.readouterr().err


def test_the_questions_macos_asks_are_written_in_both_languages(tmp_path):
    import plistlib

    contents = tmp_path / "Freefall.app" / "Contents"
    contents.mkdir(parents=True)
    with open(contents / "Info.plist", "wb") as file:
        plistlib.dump({"CFBundleIdentifier": "app.freefall.mac"}, file)

    build_dmg.write_info_plist(str(contents / "Info.plist"), "9.9.9", "https://example.org/freefall/")

    spanish = (contents / "Resources" / "es.lproj" / "InfoPlist.strings").read_text(encoding="utf-8")
    english = (contents / "Resources" / "en.lproj" / "InfoPlist.strings").read_text(encoding="utf-8")
    assert '"NSMicrophoneUsageDescription" = "Freefall escucha' in spanish and "solo en una conversación en vivo" in spanish
    assert '"NSMicrophoneUsageDescription" = "Freefall listens' in english
    assert set(build_dmg.USAGE_STRINGS) == set(build_dmg.USAGE_STRINGS_ES)
    with open(contents / "Info.plist", "rb") as file:
        assert plistlib.load(file)["CFBundleLocalizations"] == ["en", "es"]
