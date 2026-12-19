"""The app is a launcher for a runtime outside the project folder; nothing is launched here."""
import importlib.util
import os
import plistlib


def load():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "tools", "packaging", "build_app.py")
    spec = importlib.util.spec_from_file_location("build_app", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_bundle_has_a_plist_and_the_compiled_launcher_and_asks_for_the_microphone(tmp_path):
    b = load()
    launcher = tmp_path / "launcher"
    launcher.write_bytes(b"\xcf\xfa\xed\xfe compiled")
    app, changed = b.build_app(str(tmp_path / "Freefall.app"), str(launcher))
    info = plistlib.load(open(os.path.join(app, "Contents", "Info.plist"), "rb"))
    assert changed and info["CFBundleIdentifier"] == "app.freefall.launcher" and info["LSUIElement"] is True
    assert "NSMicrophoneUsageDescription" in info and "NSAppleEventsUsageDescription" in info
    exe = os.path.join(app, "Contents", "MacOS", info["CFBundleExecutable"])
    assert os.access(exe, os.X_OK) and open(exe, "rb").read() == launcher.read_bytes()


def test_a_rebuild_that_changes_nothing_leaves_the_app_and_its_permissions_alone(tmp_path):
    b = load()
    launcher = tmp_path / "launcher"
    launcher.write_bytes(b"one")
    app, _ = b.build_app(str(tmp_path / "Freefall.app"), str(launcher))
    stamp = os.stat(os.path.join(app, "Contents", "Info.plist")).st_mtime_ns
    with open(os.path.join(app, "Contents", "MacOS", "freefall"), "ab") as f:
        f.write(b" signed")                                        # what signing does to the copy in the bundle
    assert b.build_app(app, str(launcher)) == (app, False)
    assert os.stat(os.path.join(app, "Contents", "Info.plist")).st_mtime_ns == stamp
    launcher.write_bytes(b"two")                                   # a different launcher is a different app to macOS
    assert b.build_app(app, str(launcher)) == (app, True)


def test_the_launcher_starts_python_as_its_child_from_the_runtime():
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "tools", "packaging", "launcher.c"), encoding="utf-8").read()
    assert "posix_spawn(" in src and "waitpid(" in src and "execv" not in src      # a child: the app stays responsible
    assert "Application Support/Freefall/runtime" in src and '"%s/freefall", runtime' in src
    assert '"desktop.application.menubar"' in src and "FREEFALL_LOGS" in src


def test_the_runtime_gets_the_code_and_the_data_but_not_the_training_material(tmp_path):
    b = load()
    root = tmp_path / "project"
    for d in b.CODE:
        (root / d).mkdir(parents=True)
        (root / d / "__init__.py").write_text("")
    for d in ("lang", "screens", "train", "public", "eval"):
        (root / "data" / d).mkdir(parents=True)
        (root / "data" / d / "x.txt").write_text("x")
    (root / "data" / "fast.yaml").write_text("a: 1")
    (root / "models" / "selector").mkdir(parents=True)
    (root / "models" / "selector" / "weights.bin").write_text("w")
    dest = b.copy_runtime(str(root), str(tmp_path / "runtime"))
    assert sorted(os.listdir(os.path.join(dest, "data"))) == ["fast.yaml", "lang"]
    assert os.path.exists(os.path.join(dest, "models", "selector", "weights.bin"))
    assert all(os.path.exists(os.path.join(dest, d, "__init__.py")) for d in b.CODE)
