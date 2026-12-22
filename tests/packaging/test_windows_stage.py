import os
import subprocess
from pathlib import Path

import pytest

from tools.packaging import build_core
from tools.packaging.windows import stage, verify


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def symlink(target, link):
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are not available here")


class FakeRun:
    def __init__(self, ready=True, handshake="1\n", imports=(), export="numpy==1\n",
                 export_code=0, install_code=0, raise_error=None):
        self.calls, self.requirements = [], None
        self.ready, self.handshake, self.imports = ready, handshake, imports
        self.export, self.export_code, self.install_code = export, export_code, install_code
        self.raise_error = raise_error

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), kwargs))

        if self.raise_error is not None:
            raise self.raise_error
        if argv[:2] == ["uv", "export"]:
            return subprocess.CompletedProcess(argv, self.export_code, self.export, "boom")
        if argv[:3] == ["uv", "pip", "install"]:
            self.requirements = Path(argv[argv.index("-r") + 1]).read_text()
            return subprocess.CompletedProcess(argv, self.install_code, "", "boom")
        if "runtime.server" in argv:
            ready = '{"v":1,"type":"ready"}\n' if self.ready else ""
            return subprocess.CompletedProcess(argv, 0, ready, "")
        if "Bridge" in " ".join(map(str, argv)):
            return subprocess.CompletedProcess(argv, 0, self.handshake, "boom")
        return subprocess.CompletedProcess(argv, 0, "\n".join(self.imports), "")


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "checkout"
    for name in build_core.CODE:
        write(root / name / "__init__.py", "x")
        write(root / name / "compiled.pyc", "x")
    write(root / "runtime" / "server.py", "x")
    write(root / "vendor" / "third_party" / "thing.py", "unchanged")
    for name, text in (("fast.yaml", "a: 1"), ("lang/es.yaml", "x"), ("prompts/guide.txt", "x"),
                       ("world/notes.yaml", "x"),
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
    write(prefix / "python3.dll", "dll")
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


def test_staging_places_the_interpreter_its_native_and_its_sidecars(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    assert (out / "python" / "python.exe").read_text() == "MZ"
    assert (out / "python" / "freefall_native.dll").read_bytes() == b"native"
    assert (out / "python" / "python312.dll").is_file()
    assert (out / "python" / "DLLs" / "x.pyd").is_file()
    assert sorted(os.listdir(out)) == ["LICENSE", "NOTICE", "core", "python"]


def test_staging_places_the_core_packages_data_and_version(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    assert (out / "core" / "runtime" / "server.py").is_file()
    assert sorted(os.listdir(out / "core" / "data")) == ["fast.yaml", "lang", "prompts", "world"]
    assert (out / "core" / "VERSION").read_text() == "0.2.0\n"
    assert (out / "core" / "vendor" / "third_party" / "thing.py").read_text() == "unchanged"
    assert not list((out / "core").rglob("*.pyc"))


def test_staging_copies_the_release_files_to_the_payload_root(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    assert (out / "LICENSE").read_text() == "Apache-2.0"
    assert (out / "NOTICE").read_text() == "Freefall"


def test_staging_installs_binary_windows_cpu_wheels(checkout, interpreter, native, tmp_path):
    fake = FakeRun()
    out = staged(checkout, interpreter, native, tmp_path, run=fake)
    install = next(argv for argv, _ in fake.calls if argv[:3] == ["uv", "pip", "install"])

    assert str(out / "python" / "Lib" / "site-packages") in install
    assert "x86_64-pc-windows-msvc" in install and ":all:" in install and "--require-hashes" in install
    assert install[install.index("--python-version") + 1] == "3.12"


def test_staging_exports_the_frozen_full_dependency_group(checkout, interpreter, native, tmp_path):
    fake = FakeRun()

    staged(checkout, interpreter, native, tmp_path, run=fake)
    export = next(argv for argv, _ in fake.calls if argv[:2] == ["uv", "export"])

    assert export[2:6] == ["--frozen", "--no-dev", "--no-emit-project", "--group"]
    assert export[export.index("--group") + 1] == "full"


def test_staging_installs_the_exported_requirements(checkout, interpreter, native, tmp_path):
    fake = FakeRun(export="numpy==1\nhttpx==2\n")

    staged(checkout, interpreter, native, tmp_path, run=fake)

    assert fake.requirements == "numpy==1\nhttpx==2\n"


def test_staging_fills_an_existing_empty_output_folder(checkout, interpreter, native, tmp_path):
    out = tmp_path / "payload"
    out.mkdir()

    stage.stage_payload(request(checkout, interpreter, native, out), run=FakeRun())

    assert (out / "core" / "VERSION").is_file()


def test_staging_refuses_an_unsafe_interpreter_prefix(checkout, interpreter, native, tmp_path):
    relative = stage.StageRequest("python.exe", str(native), str(tmp_path / "payload"), str(checkout), "0.2.0")
    system = tmp_path / "Python312" / "python.exe"
    write(system, "MZ")
    write(tmp_path / "Python312" / "python312.dll", "dll")
    outside = stage.StageRequest(str(system), str(native), str(tmp_path / "payload"), str(checkout), "0.2.0")
    write(interpreter.parent / "pyvenv.cfg", "home = C:\\Python312")
    virtual = request(checkout, interpreter, native, tmp_path / "payload")
    real = tmp_path / "real"
    write(real / "python.exe", "MZ")
    write(real / "python312.dll", "dll")
    write(real / "BUILD", "20261009")
    symlink(real, tmp_path / "linked")
    linked = stage.StageRequest(str(tmp_path / "linked" / "python.exe"), str(native),
                                str(tmp_path / "payload"), str(checkout), "0.2.0")

    for bad in (relative, outside, virtual, linked):
        with pytest.raises(ValueError):
            stage.stage_payload(bad, run=FakeRun())


def test_staging_refuses_a_symbolic_link_inside_the_prefix(checkout, interpreter, native, tmp_path):
    symlink(interpreter.parent / "BUILD", interpreter.parent / "DLLs" / "linked.dll")

    with pytest.raises(ValueError):
        stage.stage_payload(request(checkout, interpreter, native, tmp_path / "payload"), run=FakeRun())


def test_staging_refuses_an_unsafe_output_folder(checkout, interpreter, native, tmp_path):
    occupied = tmp_path / "occupied"
    write(occupied / "keep.txt", "keep")
    (tmp_path / "real").mkdir()
    symlink(tmp_path / "real", tmp_path / "linked")

    with pytest.raises(ValueError):
        stage.stage_payload(request(checkout, interpreter, native, occupied), run=FakeRun())
    with pytest.raises(ValueError):
        stage.stage_payload(request(checkout, interpreter, native, tmp_path / "linked"), run=FakeRun())

    assert (occupied / "keep.txt").read_text() == "keep"


@pytest.mark.parametrize("name", ["libnative.dll", None])
def test_staging_refuses_a_bad_native_library(checkout, interpreter, tmp_path, name):
    path = tmp_path / (name or "freefall_native.dll")
    if name:
        path.write_bytes(b"native")
    bad = stage.StageRequest(str(interpreter), str(path), str(tmp_path / "payload"), str(checkout), "0.2.0")

    with pytest.raises(ValueError):
        stage.stage_payload(bad, run=FakeRun())


def test_staging_reports_failed_dependency_commands(checkout, interpreter, native, tmp_path):
    first = request(checkout, interpreter, native, tmp_path / "one")
    second = request(checkout, interpreter, native, tmp_path / "two")
    third = request(checkout, interpreter, native, tmp_path / "three")

    with pytest.raises(RuntimeError) as failure:
        stage.stage_payload(first, run=FakeRun(export_code=1))
    with pytest.raises(RuntimeError):
        stage.stage_payload(second, run=FakeRun(install_code=1))
    with pytest.raises(RuntimeError):
        stage.stage_payload(third, run=FakeRun(raise_error=subprocess.TimeoutExpired("uv", 1)))

    assert "boom" not in str(failure.value)


def test_verification_requires_a_complete_payload(checkout, interpreter, native, tmp_path):
    missing = verify.verify_payload(str(tmp_path / "nothing"), run=FakeRun())
    complete = verify.verify_payload(str(staged(checkout, interpreter, native, tmp_path)), run=FakeRun())

    assert any("python.exe" in problem for problem in missing)
    assert complete == []


def test_verification_reports_each_broken_check(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    not_ready = verify.verify_payload(str(out), run=FakeRun(ready=False))
    broken = verify.verify_payload(str(out), run=FakeRun(imports=["yaml: ModuleNotFoundError: no"]))
    handshake = verify.verify_payload(str(out), run=FakeRun(handshake="2\n"))
    cannot_start = verify.verify_payload(str(out), run=FakeRun(raise_error=subprocess.TimeoutExpired("python.exe", 1)))

    assert any("ready" in problem for problem in not_ready)
    assert any("yaml: ModuleNotFoundError" in problem for problem in broken)
    assert any("handshake" in problem for problem in handshake)
    assert all("boom" not in problem for problem in handshake)
    assert cannot_start


def test_verification_inspects_the_staged_interpreter_calls(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)
    fake = FakeRun()

    verify.verify_payload(str(out), run=fake)
    argv, kwargs = next((argv, kwargs) for argv, kwargs in fake.calls if "runtime.server" in argv)
    imports = next(argv for argv, _ in fake.calls if "importlib" in " ".join(map(str, argv)))

    assert argv[0] == str(out / "python" / "python.exe")
    assert kwargs["cwd"] == str(out / "core")
    for name in ("tokenizers", "torch", "torchvision", "transformers", "websockets"):
        assert name in imports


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


def test_main_reports_the_verification_outcome(checkout, interpreter, native, tmp_path, capsys):
    good = tmp_path / "good"
    bad = tmp_path / "bad"

    ok = stage.main(["--python", str(interpreter), "--native", str(native), "--out", str(good), "--verify"],
                    run=FakeRun(), root=str(checkout))
    verified = capsys.readouterr().out
    failed = stage.main(["--python", str(interpreter), "--native", str(native), "--out", str(bad), "--verify"],
                        run=FakeRun(handshake="2\n"), root=str(checkout))

    assert ok == 0 and "verified" in verified
    assert failed == 1


def test_verify_main_accepts_a_complete_payload(checkout, interpreter, native, tmp_path):
    out = staged(checkout, interpreter, native, tmp_path)

    assert verify.main(["--payload", str(out)], run=FakeRun()) == 0
