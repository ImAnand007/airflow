from pathlib import Path

from tools.packaging.build_dmg import APP_BUNDLE, DmgTarget, command_plan


def test_the_app_carries_its_own_ticket_inside_the_signed_disk_image(tmp_path: Path) -> None:
    image = str(tmp_path / "Freefall 1.dmg")
    plan = command_plan(DmgTarget("layout.py", image), "Developer ID Application: Example (TEAM)", "profile")
    build = next(index for index, command in enumerate(plan) if "dmgbuild" in command)
    submits = [index for index, command in enumerate(plan) if command[1:3] == ["notarytool", "submit"]]

    assert len(submits) == 2
    assert plan[submits[0]][3].endswith(".zip")
    assert plan[submits[0] + 1][1:] == ["stapler", "staple", APP_BUNDLE]
    assert submits[0] < build < submits[1]
    assert "--sign" in plan[build + 1] and plan[build + 1][-1] == image
    assert plan[submits[1]][3] == image
    assert plan[-1][1:] == ["stapler", "staple", image]
