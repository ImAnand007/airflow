import os
import subprocess

import pytest

from tools.packaging import build_core


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class FakeRun:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.argv = None
        self.kwargs = None

    def __call__(self, argv, **kwargs):
        self.argv, self.kwargs = argv, kwargs
        return subprocess.CompletedProcess(argv, self.returncode, self.stdout, self.stderr)


@pytest.fixture
def project(tmp_path):
    """A checkout with the core's packages and a data folder full of everything but the data."""
    root = tmp_path / "project"
    for name in build_core.CODE:
        write(root / name / "__init__.py", "x")
        write(root / name / "compiled.pyc", "x")
    for name in ("lang", "prompts", "world", "screens", "eval", "public-all", "a-folder-added-next-year"):
        write(root / "data" / name / "x.yaml", "x")
    write(root / "data" / "fast.yaml", "a: 1")
    write(root / "data" / "recording.wav", "a voice")
    write(root / "data" / "capture_apps.yaml", "skip: [the apps of whoever trains]")
    return root


def test_the_code_and_the_data_are_copied_into_the_core(project, tmp_path):
    core = tmp_path / "core"

    build_core.build_core(str(project), str(core), "0.2.0")

    # Only what the core reads is named: a folder nobody listed (recordings, screens, a training
    # set) never travels in a release.
    assert sorted(os.listdir(core / "data")) == ["fast.yaml", "lang", "prompts", "world"]
    assert all((core / name / "__init__.py").exists() for name in build_core.CODE)
    assert not any((core / name / "compiled.pyc").exists() for name in build_core.CODE)


def test_the_core_carries_the_release_string(project, tmp_path):
    core = tmp_path / "core"

    build_core.build_core(str(project), str(core), "0.2.0")

    assert (core / build_core.VERSION_FILE).read_text() == "0.2.0\n"


def test_a_second_build_replaces_the_older_core(project, tmp_path):
    core = tmp_path / "core"
    write(core / "stale.py", "x")

    build_core.build_core(str(project), str(core), "0.2.0")

    assert not (core / "stale.py").exists()


def test_the_core_check_reads_ready_from_the_core(tmp_path):
    fake = FakeRun(stdout='{"v":1,"type":"ready","core_version":"0.2.0"}\n')

    ok, output = build_core.check_core("/runtime/bin/python3", str(tmp_path), run=fake)

    assert ok and "ready" in output
    assert fake.argv[-2:] == ["-m", "runtime.server"]
    assert fake.kwargs["cwd"] == str(tmp_path)
    assert fake.kwargs["input"].startswith('{"v":1,"type":"hello"')


def test_the_core_check_does_not_write_bytecode(tmp_path):
    fake = FakeRun(stdout='{"v":1,"type":"ready","core_version":"0.2.0"}\n')

    build_core.check_core("/runtime/bin/python3", str(tmp_path), run=fake)

    assert "-B" in fake.argv


def test_the_core_check_fails_when_the_core_writes_no_ready(tmp_path):
    ok, _output = build_core.check_core("/runtime/bin/python3", str(tmp_path),
                                        run=FakeRun(returncode=1, stderr="ImportError"))

    assert not ok


def test_a_noisy_line_before_ready_is_ignored():
    records = "starting\nnot json\n" + '{"v":1,"type":"ready"}\n'

    assert build_core.has_ready(records)


def test_a_missing_ready_is_not_found():
    assert not build_core.has_ready('{"v":1,"type":"error","message":"no"}\n')


def test_building_a_core_archive_names_it_after_the_release(project, tmp_path):
    from tools.packaging.archives import build_archive, digest_and_size

    core = tmp_path / "core"
    build_core.build_core(str(project), str(core), "0.2.0")
    archive = tmp_path / "core-0.2.0.tar.xz"

    build_archive(str(core), str(archive))

    checksum, size = digest_and_size(str(archive))
    assert len(checksum) == 64 and size > 0
