import os
import stat
import subprocess
import tarfile

import pytest

from tools.packaging import archives, build_runtime, macho, pruning

MACHO_MAGIC = b"\xcf\xfa\xed\xfe"


def make_macho(path):
    path.write_bytes(MACHO_MAGIC + b"payload")


# ---------------------------------------------------------------- the build key


def test_the_same_inputs_give_the_same_key():
    first = build_runtime.runtime_key("3.12", ("torch",))
    second = build_runtime.runtime_key("3.12", ("torch",))

    assert first == second and len(first) == build_runtime.KEY_LENGTH
    assert all(character in "0123456789abcdef" for character in first)


def test_a_different_python_version_is_a_different_key():
    assert build_runtime.runtime_key("3.12", ("torch",)) != build_runtime.runtime_key("3.13", ("torch",))


def test_leaving_a_package_out_is_a_different_key():
    assert build_runtime.runtime_key("3.12", ("torch",)) != build_runtime.runtime_key("3.12", ("torch", "numpy"))


def test_the_key_ignores_the_order_and_the_spelling_of_the_names():
    forwards = build_runtime.runtime_key("3.12", ("Torch", "numpy"))
    backwards = build_runtime.runtime_key("3.12", ("numpy", "torch"))

    assert forwards == backwards


def test_torch_is_left_out_by_default():
    assert build_runtime.effective_excludes([]) == ("torch",)
    assert build_runtime.effective_excludes(["transformers"]) == ("torch", "transformers")


def test_naming_a_package_that_is_already_left_out_changes_nothing():
    assert build_runtime.effective_excludes(["torch"]) == ("torch",)
    assert build_runtime.runtime_key("3.12", build_runtime.effective_excludes(["torch"])) == \
        build_runtime.runtime_key("3.12", build_runtime.effective_excludes([]))


def test_the_key_flag_prints_twelve_hex_characters_and_builds_nothing(capsys):
    code = build_runtime.main(["--key"])

    printed = capsys.readouterr().out.strip()
    assert code == 0 and len(printed) == build_runtime.KEY_LENGTH
    assert all(character in "0123456789abcdef" for character in printed)


def test_building_without_a_folder_says_so(capsys):
    code = build_runtime.main([])

    assert code == 1 and "--out" in capsys.readouterr().err


# ---------------------------------------------------------------- prune rules


def test_the_prune_takes_the_bytecode_and_a_packages_test_suite(tmp_path):
    runtime = tmp_path / "runtime"
    keep = runtime / "lib" / "python3.12" / "site-packages" / "pkg"
    drop = keep / "tests"
    drop.mkdir(parents=True)
    (drop / "test_pkg.py").write_text("x")
    (keep / "__init__.py").write_text("x")
    cache = runtime / "lib" / "python3.12" / "pkg" / "__pycache__"
    cache.mkdir(parents=True)
    (cache / "mod.cpython-312.pyc").write_bytes(b"x")

    removed = pruning.prune_tree(str(runtime))

    assert "lib/python3.12/site-packages/pkg/tests" in removed
    assert "lib/python3.12/pkg/__pycache__" in removed
    assert (keep / "__init__.py").exists()


def test_the_prune_takes_headers_static_libraries_and_the_tk_libraries(tmp_path):
    runtime = tmp_path / "runtime"
    torch = runtime / "lib" / "python3.12" / "site-packages" / "torch"
    (torch / "include").mkdir(parents=True)
    (torch / "include" / "torch.h").write_text("x")
    (torch / "lib").mkdir()
    (torch / "lib" / "libtorch.a").write_bytes(b"x")
    (torch / "__init__.py").write_text("x")
    (runtime / "lib" / "libtcl9.0.dylib").parent.mkdir(parents=True, exist_ok=True)
    (runtime / "lib" / "libtcl9.0.dylib").write_bytes(b"x")

    removed = pruning.prune_tree(str(runtime))

    assert not (torch / "include").exists()
    assert not (torch / "lib" / "libtorch.a").exists()
    assert not (runtime / "lib" / "libtcl9.0.dylib").exists()
    assert (torch / "__init__.py").exists()
    assert len(removed) == 3


def test_pip_and_setuptools_are_left_out(tmp_path):
    runtime = tmp_path / "runtime"
    for name in ("pip", "setuptools", "wheel"):
        folder = runtime / "lib" / "python3.12" / "site-packages" / name
        folder.mkdir(parents=True)
        (folder / "__init__.py").write_text("x")
    (runtime / "lib" / "python3.12" / "site-packages" / "pip-26.2.1.dist-info").mkdir()

    pruning.prune_tree(str(runtime))

    assert not (runtime / "lib" / "python3.12" / "site-packages" / "pip").exists()
    assert not (runtime / "lib" / "python3.12" / "site-packages" / "setuptools").exists()
    assert not (runtime / "lib" / "python3.12" / "site-packages" / "pip-26.2.1.dist-info").exists()


def test_a_record_that_names_a_removed_file_goes_with_it(tmp_path):
    runtime = tmp_path / "runtime"
    info = runtime / "lib" / "python3.12" / "site-packages" / "pkg-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "RECORD").write_text("pkg/tests/test_pkg.py,sha256=x,1\npkg/__init__.py,sha256=y,2\n")
    package = runtime / "lib" / "python3.12" / "site-packages" / "pkg"
    (package / "tests").mkdir(parents=True)
    (package / "tests" / "test_pkg.py").write_text("x")
    (package / "__init__.py").write_text("x")

    pruning.prune_tree(str(runtime))

    assert not (info / "RECORD").exists()


def test_a_record_that_names_only_kept_files_stays(tmp_path):
    runtime = tmp_path / "runtime"
    info = runtime / "lib" / "python3.12" / "site-packages" / "pkg-1.0.dist-info"
    info.mkdir(parents=True)
    package = runtime / "lib" / "python3.12" / "site-packages" / "pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("x")
    (info / "RECORD").write_text("pkg/__init__.py,sha256=y,2\n")

    pruning.prune_tree(str(runtime))

    assert (info / "RECORD").exists()


# ---------------------------------------------------------------- the archive


def test_two_builds_of_the_same_tree_are_byte_identical(tmp_path):
    tree = tmp_path / "tree"
    (tree / "lib" / "python3.12").mkdir(parents=True)
    (tree / "lib" / "python3.12" / "module.py").write_text("x = 1\n")
    (tree / "VERSION").write_text("0.2.0\n")
    os.symlink("python3.12", tree / "bin-link")

    first = tmp_path / "one.tar.xz"
    second = tmp_path / "two.tar.xz"
    archives.build_archive(str(tree), str(first))
    archives.build_archive(str(tree), str(second))

    assert first.read_bytes() == second.read_bytes()


def test_the_archive_has_no_owner_and_a_fixed_mtime(tmp_path):
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "VERSION").write_text("0.2.0\n")
    archive = tmp_path / "one.tar.xz"
    archives.build_archive(str(tree), str(archive))

    with tarfile.open(archive) as tar:
        member = tar.getmember("VERSION")

    assert member.mtime == 0 and member.uid == 0 and member.gid == 0
    assert member.uname == "" and member.gname == ""


# ---------------------------------------------------------------- finding Mach-O


def test_is_macho_reads_the_signature(tmp_path):
    binary = tmp_path / "lib.so"
    make_macho(binary)
    text = tmp_path / "notes.txt"
    text.write_text("hello")

    assert macho.is_macho(str(binary))
    assert not macho.is_macho(str(text))


def test_the_walk_signs_only_the_mach_o_files_with_the_entitlements(tmp_path, monkeypatch):
    tree = tmp_path / "runtime"
    tree.mkdir()
    make_macho(tree / "python3.12")
    make_macho(tree / "lib.so")
    (tree / "notes.txt").write_text("hello")

    log = tmp_path / "codesign.log"
    fake = tmp_path / "bin"
    fake.mkdir()
    script = fake / "codesign"
    script.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\n')
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ['PATH']}")

    signed = macho.sign_tree(str(tree), macho.Signature("Developer ID Application: Example",
                                                        "/tmp/runtime.entitlements"))

    lines = log.read_text().splitlines()
    assert len(lines) == 2 and all(line.endswith("python3.12") or line.endswith("lib.so") for line in lines)
    assert all("--options runtime" in line for line in lines)
    assert all("/tmp/runtime.entitlements" in line for line in lines)
    assert sorted(os.path.basename(path) for path in signed) == ["lib.so", "python3.12"]


def test_without_codesign_on_path_signing_says_so(tmp_path, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    with pytest.raises(macho.SigningError, match="codesign"):
        macho.sign_tree(str(tmp_path), macho.Signature("identity", "/tmp/e"))


def test_without_an_identity_nothing_is_signed(tmp_path, monkeypatch):
    monkeypatch.delenv("FREEFALL_SIGN_IDENTITY", raising=False)

    assert build_runtime.sign_runtime(str(tmp_path), None) == []


# ---------------------------------------------------------------- the import check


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


def test_the_interpreter_is_found_inside_a_built_runtime(tmp_path):
    from tools.packaging import interpreter

    runtime = tmp_path / "runtime"
    (runtime / "bin").mkdir(parents=True)
    (runtime / "bin" / "python3").write_text("")

    assert interpreter.python_executable(str(runtime)).endswith("bin/python3")


def test_a_runtime_without_an_interpreter_says_so(tmp_path):
    from tools.packaging import interpreter

    with pytest.raises(RuntimeError, match="bin"):
        interpreter.python_executable(str(tmp_path / "runtime"))


def test_copying_the_python_keeps_its_internal_symlink(tmp_path):
    source = tmp_path / "python"
    (source / "bin").mkdir(parents=True)
    (source / "bin" / "python3.12").write_text("binary")
    os.symlink("python3.12", source / "bin" / "python3")

    build_runtime.copy_python(str(source), str(tmp_path / "runtime"))

    runtime = tmp_path / "runtime"
    assert (runtime / "bin" / "python3.12").is_file()
    assert os.path.islink(runtime / "bin" / "python3")


def test_resolve_python_reads_the_path_uv_prints(tmp_path):
    fake = FakeRun(stdout="/Users/someone/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12\n")

    prefix = build_runtime.resolve_python("3.12", run=fake)

    assert prefix == "/Users/someone/.local/share/uv/python/cpython-3.12-macos-aarch64-none"


def test_the_export_prunes_every_excluded_package():
    fake = FakeRun(stdout="mlx-whisper==0.4.3 \\\n    --hash=sha256:abc\n")

    requirements = build_runtime.export_requirements(["Torch", "transformers"], run=fake)

    assert requirements == fake.stdout
    assert fake.argv == [
        "uv", "export", "--frozen", "--no-dev", "--no-emit-project",
        "--prune", "torch", "--prune", "transformers",
        "--no-header", "--no-annotate", "--format", "requirements-txt",
    ]
    assert "--override" not in fake.argv


def test_the_export_without_exclusions_prunes_nothing():
    fake = FakeRun(stdout="numpy==2.2.6\n")

    build_runtime.export_requirements((), run=fake)

    assert "--prune" not in fake.argv


def test_installation_feeds_hashed_requirements_with_the_deployment_target(tmp_path):
    runtime = tmp_path / "runtime"
    (runtime / "bin").mkdir(parents=True)
    (runtime / "bin" / "python3").write_text("")
    hashed = "numpy==2.2.6 \\\n    --hash=sha256:abc\n"
    commands = []
    environments = []

    def run(command, capture_output=True, text=True, **kwargs):
        commands.append(command)
        environments.append(kwargs.get("env"))
        if command[:2] == ["uv", "export"]:
            return subprocess.CompletedProcess(command, 0, hashed, "")
        return subprocess.CompletedProcess(command, 0, "", "")

    build_runtime.install_packages(str(runtime), ["Torch"], run=run)

    request = tmp_path / build_runtime.REQUIREMENTS_FILE
    install = commands[1]
    assert request.read_text() == hashed
    assert install[:4] == ["uv", "pip", "install", "--python"]
    assert "--require-hashes" in install and "--no-deps" in install
    assert install[install.index("--python-platform") + 1] == "aarch64-apple-darwin"
    assert install[install.index("-r") + 1] == str(request)
    assert environments[1]["MACOSX_DEPLOYMENT_TARGET"] == "14.0"
    assert "--override" not in install


def test_an_export_failure_stops_the_installation(tmp_path):
    runtime = tmp_path / "runtime"
    (runtime / "bin").mkdir(parents=True)
    (runtime / "bin" / "python3").write_text("")
    fake = FakeRun(returncode=1, stderr="lock file missing")

    with pytest.raises(RuntimeError, match="lock file missing"):
        build_runtime.install_packages(str(runtime), run=fake)


def test_a_module_the_product_needs_that_does_not_import_fails_the_build(tmp_path):
    runtime = tmp_path / "runtime"
    (runtime / "bin").mkdir(parents=True)
    (runtime / "bin" / "python3").write_text("")

    def run(command, capture_output=True, text=True, timeout=None, cwd=None):
        return subprocess.CompletedProcess(command, 0, "mlx_whisper: ModuleNotFoundError: No module named 'numpy.testing'\n", "")

    assert build_runtime.check_imports(str(runtime), ("mlx_whisper",), run=run) == [
        "mlx_whisper: ModuleNotFoundError: No module named 'numpy.testing'"]


def test_a_helper_package_other_packages_import_is_not_pruned(tmp_path):
    from tools.packaging import pruning
    (tmp_path / "numpy" / "testing").mkdir(parents=True)
    (tmp_path / "numpy" / "testing" / "__init__.py").write_text("x")
    (tmp_path / "numpy" / "tests").mkdir()
    (tmp_path / "numpy" / "tests" / "test_x.py").write_text("x")

    pruning.prune_tree(str(tmp_path))

    assert (tmp_path / "numpy" / "testing" / "__init__.py").exists() and not (tmp_path / "numpy" / "tests").exists()
