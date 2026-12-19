from tools.packaging import verification

RELEASE = "0.2.0"


def _refuse_release_read() -> str:
    raise AssertionError("the project release must not be read when --release is supplied")


def test_an_explicit_release_is_used_without_reading_the_project_release() -> None:
    arguments = verification.parse_arguments(["--release", RELEASE], release_reader=_refuse_release_read)

    assert arguments.release == RELEASE


def test_the_project_release_is_used_when_no_release_is_supplied() -> None:
    arguments = verification.parse_arguments([], release_reader=lambda: RELEASE)

    assert arguments.release == RELEASE
