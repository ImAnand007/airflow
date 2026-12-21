import os
import subprocess
from pathlib import Path

import pytest

from tools.packaging.windows import core, stage, verify


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def symlink(target, link):
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are not available here")


class FakeRun:
    """A process launcher that answers the staging and verification commands."""

    def __init__(self, ready=True, handshake="1\n", imports=(), export="numpy==1\n",
                 export_code=0, install_code=0):
        self.calls, self.requirements = [], None
        self.ready, self.handshake = ready, handshake
        self.imports = imports
        self.export, self.export_code = export, export_code
        self.install_code = install_code

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), kwargs))
        joined = " ".join(map(str, argv))

        if argv[:2] == ["uv", "export"]:
            return subprocess.CompletedProcess(argv, self.export_code, self.export, "boom")
        if argv[:3] == ["uv", "pip", "install"]:
            self.requirements = Path(argv[argv.index("-r") + 1]).read_text()
            return subprocess.CompletedProcess(argv, self.install_code, "", "boom")
        if "runtime.server" in argv:
            ready = '{"v":1,"type":"ready"}\n' if self.ready else ""
            return subprocess.CompletedProcess(argv, 0, ready, "")
        if "Bridge" in joined:
            return subprocess.CompletedProcess(argv, 0, self.handshake, "")
        return subprocess.CompletedProcess(argv, 0, "\n".join(self.imports), "")


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "checkout"
    for name in core.CODE_FOLDERS:
        write(root / name / "__init__.py", "x")
        write(root / name / "compiled.pyc", "x")
    write(root / "runtime" / "server.py", "x")
    write(root / "vendor" / "third_party" / "thing.py", "unchanged")
    for name, text in (("fast.yaml", "a: 1"), ("lang/es.yaml", "x"), ("prompts/guide.txt", "x"),
                       ("screens/a.yaml", "x"), ("eval/a.yaml", "x"), ("recording.wav", "v"),
                       (".hidden.yaml", "x")):
        write(root / "data" / name, text)
    write(root / "LICENSE", "Apache-2.0")
    write(root / "NOTICE", "Freefall")
    return root


@pytest.fixture
def interpreter(tmp_path):
    prefix = tmp_path / "uv" / "cpython-3.12.15-windows-x86_64-none"
    write(prefix / "python.exe", "MZ")
    write(prefix / "python312.dll", "dll")
    write(prefix / "BUILD", "20261009")
    write(prefix / "Lib" / "site-packages" / ".keep", "")
    write(prefix / "DLLs" / "x.pyd", "pyd")
    return prefix / "python.exe"


@pytest.fixture
def native(tmp_path):
    path = tmp_path / "freefall_native.dll"
    path.write_bytes(b"native")
    return path


def request(checkout, interpreter, native, out, release="0.2.0"):
    return stage.StageRequest(str(interpreter), str(native), str(out), str(checkout), release)


def staged(checkout, interpreter, native, tmp_path, run=None):
    out = tmp_path / "payload"
    stage.stage_payload(request(checkout, interpreter, native, out), run=run or FakeRun())
    return out


def test_staging_copies_the_interpreter_and_the_native_library(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    assert (out / "python" / "python.exe").read_text() == "MZ"
    assert (out / "python" / "freefall_native.dll").read_bytes() == b"native"


def test_staging_places_the_core_packages_data_and_version(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    assert (out / "core" / "runtime" / "server.py").is_file()
    assert sorted(os.listdir(out / "core" / "data")) == ["fast.yaml", "lang", "prompts"]
    assert (out / "core" / "VERSION").read_text() == "0.2.0\n"


def test_staging_copies_the_release_files_to_the_payload_root(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    assert (out / "LICENSE").read_text() == "Apache-2.0"
    assert (out / "NOTICE").read_text() == "Freefall"


def test_staging_leaves_vendor_unchanged(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    assert (out / "core" / "vendor" / "third_party" / "thing.py").read_text() == "unchanged"


def test_staging_excludes_generated_bytecode(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    assert not list((out / "core").rglob("*.pyc"))


def test_staging_installs_binary_windows_dependencies(checkout, interpreter, native, tmp_path):
    fake = FakeRun()
    out = staged(checkout, interpreter, native, tmp_path, run=fake)
    install = next(argv for argv, _ in fake.calls if argv[:3] == ["uv", "pip", "install"])
    export = next(argv for argv, _ in fake.calls if argv[:2] == ["uv", "export"])

    assert str(out / "python" / "Lib" / "site-packages") in install
    assert "x86_64-pc-windows-msvc" in install and ":all:" in install and "--require-hashes" in install
    assert "--frozen" in export and "--no-dev" in export and "--no-emit-project" in export


def test_staging_installs_the_exported_requirements(checkout, interpreter, native, tmp_path):
    fake = FakeRun(export="numpy==1\nhttpx==2\n")

    staged(checkout, interpreter, native, tmp_path, run=fake)

    assert fake.requirements == "numpy==1\nhttpx==2\n"


def test_staging_refuses_a_relative_interpreter(checkout, native, tmp_path):
    bad = stage.StageRequest("python.exe", str(native), str(tmp_path / "payload"), str(checkout), "0.2.0")

    with pytest.raises(ValueError):
        stage.stage_payload(bad, run=FakeRun())


def test_staging_refuses_a_system_interpreter_without_the_build_marker(checkout, tmp_path):
    system = tmp_path / "Python312" / "python.exe"
    write(system, "MZ")
    write(tmp_path / "Python312" / "python312.dll", "dll")
    bad = stage.StageRequest(str(system), str(tmp_path / "freefall_native.dll"),
                             str(tmp_path / "payload"), str(checkout), "0.2.0")

    with pytest.raises(ValueError):
        stage.stage_payload(bad, run=FakeRun())


def test_staging_refuses_a_symbolic_link_inside_the_prefix(checkout, interpreter, native, tmp_path):
    symlink(interpreter.parent / "BUILD", interpreter.parent / "DLLs" / "linked.dll")

    with pytest.raises(ValueError):
        stage.stage_payload(request(checkout, interpreter, native, tmp_path / "payload"), run=FakeRun())


def test_staging_refuses_a_non_empty_output_folder_without_deleting_it(checkout, interpreter, native, tmp_path):
    out = tmp_path / "payload"
    write(out / "keep.txt", "keep")

    with pytest.raises(ValueError):
        stage.stage_payload(request(checkout, interpreter, native, out), run=FakeRun())

    assert (out / "keep.txt").read_text() == "keep"


def test_staging_refuses_a_linked_output_folder(checkout, interpreter, native, tmp_path):
    (tmp_path / "real").mkdir()
    symlink(tmp_path / "real", tmp_path / "payload")

    with pytest.raises(ValueError):
        stage.stage_payload(request(checkout, interpreter, native, tmp_path / "payload"), run=FakeRun())


@pytest.mark.parametrize("name", ["libnative.dll", None])
def test_staging_refuses_a_bad_native_library(checkout, interpreter, tmp_path, name):
    path = tmp_path / (name or "freefall_native.dll")
    if name:
        path.write_bytes(b"native")
    bad = stage.StageRequest(str(interpreter), str(path), str(tmp_path / "payload"), str(checkout), "0.2.0")

    with pytest.raises(ValueError):
        stage.stage_payload(bad, run=FakeRun())


def test_a_failed_export_stops_staging(checkout, interpreter, native, tmp_path):
    with pytest.raises(RuntimeError):
        stage.stage_payload(request(checkout, interpreter, native, tmp_path / "payload"), run=FakeRun(export_code=1))


def test_a_failed_install_stops_staging(checkout, interpreter, native, tmp_path):
    with pytest.raises(RuntimeError):
        stage.stage_payload(request(checkout, interpreter, native, tmp_path / "payload"), run=FakeRun(install_code=1))


def test_verification_reports_a_missing_interpreter(tmp_path):
    problems = verify.verify_payload(str(tmp_path / "payload"), run=FakeRun())

    assert any("python.exe" in problem for problem in problems)


def test_verification_passes_for_a_complete_payload(checkout, interpreter, native, tmp_path):
    assert verify.verify_payload(str(staged(checkout, interpreter, native, tmp_path)), run=FakeRun()) == []


def test_verification_reports_a_core_that_does_not_answer_ready(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    problems = verify.verify_payload(str(out), run=FakeRun(ready=False))

    assert any("ready" in problem for problem in problems)


def test_verification_reports_a_module_that_does_not_import(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    problems = verify.verify_payload(str(out), run=FakeRun(imports=["yaml: ModuleNotFoundError: no"]))

    assert any("yaml: ModuleNotFoundError" in problem for problem in problems)


def test_verification_reports_a_wrong_handshake(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    problems = verify.verify_payload(str(out), run=FakeRun(handshake="2\n"))

    assert any("handshake" in problem for problem in problems)


def test_verification_runs_the_staged_interpreter_with_the_core_folder(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)
    fake = FakeRun()

    verify.verify_payload(str(out), run=fake)

    argv, kwargs = next((argv, kwargs) for argv, kwargs in fake.calls if "runtime.server" in argv)
    assert argv[0] == str(out / "python" / "python.exe")
    assert kwargs["cwd"] == str(out / "core")


def test_main_stages_the_payload(checkout, interpreter, native, tmp_path):
    out = tmp_path / "payload"

    code = stage.main(["--python", str(interpreter), "--native", str(native), "--out", str(out)],
                      run=FakeRun(), root=str(checkout))

    assert code == 0
    assert (out / "core" / "VERSION").read_text() == stage.release_version() + "\n"


def test_main_refuses_a_non_empty_output_folder(checkout, interpreter, native, tmp_path):
    out = tmp_path / "payload"
    write(out / "keep.txt", "keep")

    assert stage.main(["--python", str(interpreter), "--native", str(native), "--out", str(out)],
                      run=FakeRun(), root=str(checkout)) == 1


def test_main_verifies_when_asked(checkout, interpreter, native, tmp_path, capsys):
    out = tmp_path / "payload"

    code = stage.main(["--python", str(interpreter), "--native", str(native), "--out", str(out), "--verify"],
                      run=FakeRun(), root=str(checkout))

    assert code == 0
    assert "verified" in capsys.readouterr().out


def test_main_fails_when_verification_finds_a_problem(checkout, interpreter, native, tmp_path):
    out = tmp_path / "payload"

    code = stage.main(["--python", str(interpreter), "--native", str(native), "--out", str(out), "--verify"],
                      run=FakeRun(handshake="2\n"), root=str(checkout))

    assert code == 1


def test_verify_main_accepts_a_complete_payload(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    assert verify.main(["--payload", str(out)], run=FakeRun()) == 0
