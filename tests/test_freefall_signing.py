from pathlib import Path

import pytest

from tools.packaging import build_dmg, signing


FINGERPRINT = "A4" * 20


def test_signing_is_local_to_the_checkout_and_explicit_settings_win(tmp_path: Path) -> None:
    setting = tmp_path / "identity"
    assert signing.signing_identity({}, setting) is None

    setting.write_text(FINGERPRINT + "\n", encoding="ascii")
    assert signing.signing_identity({}, setting) == FINGERPRINT
    assert signing.signing_identity({"FREEFALL_SIGN_IDENTITY": "release"}, setting) == "release"


@pytest.mark.parametrize("invalid", ["", "-", "1234", "Z" * 40, FINGERPRINT + "\n" + FINGERPRINT])
def test_invalid_local_identity_cannot_silently_change_the_app_signature(tmp_path: Path, invalid: str) -> None:
    setting = tmp_path / "identity"
    setting.write_text(invalid, encoding="ascii")
    with pytest.raises(ValueError):
        signing.signing_identity({}, setting)


def test_local_identity_signs_both_outputs_without_a_notary_profile(tmp_path: Path) -> None:
    target = build_dmg.DmgTarget(str(tmp_path / "settings.py"), str(tmp_path / "Freefall.dmg"))
    commands = build_dmg.command_plan(target, FINGERPRINT, None)
    signatures = [command for command in commands if "--sign" in command]
    assert [command[-1] for command in signatures] == [build_dmg.APP_BUNDLE, target.dmg]
    assert all(command[command.index("--sign") + 1] == FINGERPRINT for command in signatures)
    assert all("--timestamp" in command for command in signatures)
    assert "runtime" in signatures[0]
    assert commands[-1] == [build_dmg.CODESIGN, "--verify", "--strict", target.dmg]
    assert not any("notarytool" in command for command in commands)
