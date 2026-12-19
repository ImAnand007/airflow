from __future__ import annotations


def signed_image_commands(
    build: list[str], signing: tuple[str, str], application: tuple[str, str]
) -> list[list[str]]:
    """Staple the app before building, signing and notarizing its container."""
    identity, profile = signing
    bundle, archive = application
    image = build[-1]
    submit = ["/usr/bin/xcrun", "notarytool", "submit"]
    options = ["--keychain-profile", profile, "--wait"]
    ticket = ["/usr/bin/xcrun", "stapler"]

    return [
        ["/usr/bin/ditto", "-c", "-k", "--keepParent", bundle, archive],
        [*submit, archive, *options],
        [*ticket, "staple", bundle],
        [*ticket, "validate", bundle],
        build,
        ["/usr/bin/codesign", "--force", "--timestamp", "--sign", identity, image],
        ["/usr/bin/codesign", "--verify", "--strict", image],
        [*submit, image, *options],
        [*ticket, "staple", image],
    ]
