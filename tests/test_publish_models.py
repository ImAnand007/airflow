import json
import os
import pathlib
import subprocess
import tarfile

from tools.packaging import publish_models

TAG = "models-v1"


class FakeRun:
    def __init__(self, release_exists=False, refuse=None):
        self.commands = []
        self.release_exists = release_exists
        self.refuse = refuse or []

    def __call__(self, command, **kwargs):
        self.commands.append(list(command))
        if command[0] == publish_models.XZ:
            tar_path = command[-1]
            pathlib.Path(tar_path + ".xz").write_bytes(b"compressed " + tar_path.encode())
            os.remove(tar_path)
            return subprocess.CompletedProcess(command, 0, "", "")
        if list(command[:2]) in [list(prefix) for prefix in self.refuse]:
            return subprocess.CompletedProcess(command, 1, "", "refused")
        if command[:3] == [publish_models.GH, "release", "view"]:
            return subprocess.CompletedProcess(command, 0 if self.release_exists else 1, "", "")
        if command[:2] == [publish_models.GH, "repo"]:
            return subprocess.CompletedProcess(command, 0, "owner/repo\n", "")
        return subprocess.CompletedProcess(command, 0, "", "")

    def of_kind(self, *prefix):
        return [command for command in self.commands if list(command[:len(prefix)]) == list(prefix)]


def fake_packer(work):
    folders = {}
    for name in ("selector", "stt"):
        folder = os.path.join(work, "packed", name)
        pathlib.Path(folder).mkdir(parents=True)
        (pathlib.Path(folder) / "weights.bin").write_bytes(b"weights of " + name.encode())
        (pathlib.Path(folder) / "nested").mkdir()
        (pathlib.Path(folder) / "nested" / "config.json").write_text("{}")
        folders[name] = folder
    return folders


def test_the_archive_is_named_after_its_own_digest(tmp_path):
    folder = tmp_path / "selector"
    folder.mkdir()
    (folder / "weights.bin").write_bytes(b"weights")

    archive = publish_models.archive_model("selector", str(folder), str(tmp_path), run=FakeRun())

    from tools.packaging.archives import digest_and_size

    checksum, _size = digest_and_size(archive)
    assert os.path.basename(archive) == f"selector-{checksum[:8]}.tar.xz"


def test_the_archive_holds_the_model_at_its_root(tmp_path):
    folder = tmp_path / "selector"
    (folder / "nested").mkdir(parents=True)
    (folder / "weights.bin").write_bytes(b"weights")
    (folder / "nested" / "config.json").write_text("{}")

    tar_path = publish_models.write_tar(str(folder), str(tmp_path / "selector.tar"))

    with tarfile.open(tar_path) as tar:
        names = sorted(tar.getnames())

    assert names == ["nested", "nested/config.json", "weights.bin"]


def test_the_tar_is_reproducible_across_host_timestamps(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    for folder, timestamp in ((first, 1_000_000), (second, 2_000_000)):
        (folder / "nested").mkdir(parents=True)
        (folder / "weights.bin").write_bytes(b"weights")
        (folder / "nested" / "config.json").write_text("{}")
        os.symlink("weights.bin", folder / "weights-link")
        for path in folder.rglob("*"):
            if not path.is_symlink():
                os.utime(path, (timestamp, timestamp))

    first_tar = publish_models.write_tar(str(first), str(tmp_path / "first.tar"))
    second_tar = publish_models.write_tar(str(second), str(tmp_path / "second.tar"))

    assert pathlib.Path(first_tar).read_bytes() == pathlib.Path(second_tar).read_bytes()


def test_the_tar_strips_build_host_metadata_and_keeps_safe_links(tmp_path):
    folder = tmp_path / "selector"
    folder.mkdir()
    (folder / "weights.bin").write_bytes(b"weights")
    os.symlink("weights.bin", folder / "weights-link")

    tar_path = publish_models.write_tar(str(folder), str(tmp_path / "selector.tar"))

    with tarfile.open(tar_path) as tar:
        members = {member.name: member for member in tar.getmembers()}

    assert sorted(members) == ["weights-link", "weights.bin"]
    for member in members.values():
        assert member.mtime == 0
        assert member.uid == 0 and member.gid == 0
        assert member.uname == "" and member.gname == ""
    assert members["weights-link"].issym()
    assert members["weights-link"].linkname == "weights.bin"


def test_the_dry_run_prints_every_command_and_writes_nothing(tmp_path, capsys):
    run = FakeRun()
    release_file = tmp_path / "models.release.json"

    code = publish_models.main(["--tag", TAG, "--dry-run"], packer=fake_packer, run=run,
                               release_file=str(release_file))

    printed = capsys.readouterr().out
    assert code == 0
    assert "release create" in printed and "release upload" in printed
    assert run.of_kind(publish_models.GH, "release", "upload") == []
    assert not release_file.exists()


def test_a_real_run_uploads_every_archive_and_writes_the_release_file(tmp_path):
    run = FakeRun()
    release_file = tmp_path / "models.release.json"

    code = publish_models.main(["--tag", TAG], packer=fake_packer, run=run, release_file=str(release_file))

    uploads = run.of_kind(publish_models.GH, "release", "upload")
    assert code == 0 and len(uploads) == 2
    assert len(run.of_kind(publish_models.GH, "release", "create")) == 1

    document = json.loads(release_file.read_text())
    assert document["tag"] == TAG
    assert [item["id"] for item in document["items"]] == ["models/selector", "models/stt"]


def test_every_published_url_is_absolute_and_points_at_the_asset(tmp_path):
    run = FakeRun()
    release_file = tmp_path / "models.release.json"

    publish_models.main(["--tag", TAG], packer=fake_packer, run=run, release_file=str(release_file))

    for item in json.loads(release_file.read_text())["items"]:
        assert item["url"].startswith(f"https://github.com/owner/repo/releases/download/{TAG}/")
        assert item["url"].endswith(os.path.basename(item["url"]))
        assert item["kind"] == "archive" and item["unpack_to"] == item["id"]
        assert len(item["sha256"]) == 64 and item["bytes"] > 0


def test_the_release_is_created_only_when_it_is_missing(tmp_path):
    run = FakeRun(release_exists=True)

    publish_models.main(["--tag", TAG], packer=fake_packer, run=run,
                        release_file=str(tmp_path / "models.release.json"))

    assert run.of_kind(publish_models.GH, "release", "create") == []
    assert len(run.of_kind(publish_models.GH, "release", "upload")) == 2


def test_no_models_packed_is_an_error(tmp_path, capsys):
    code = publish_models.main(["--tag", TAG], packer=lambda work: {}, run=FakeRun(),
                               release_file=str(tmp_path / "models.release.json"))

    assert code == 1 and "nothing to publish" in capsys.readouterr().err


def test_a_refused_upload_is_an_error(tmp_path, capsys):
    run = FakeRun(refuse=[[publish_models.GH, "release"]])

    code = publish_models.main(["--tag", TAG], packer=fake_packer, run=run,
                               release_file=str(tmp_path / "models.release.json"))

    assert code == 1 and "refused" in capsys.readouterr().err


def test_the_release_file_ends_with_a_newline(tmp_path):
    path = tmp_path / "models.release.json"

    publish_models.write_release_file(publish_models.release_document(TAG, []), str(path))

    text = path.read_text()
    assert text.endswith("\n") and json.loads(text)["tag"] == TAG


def test_the_titles_of_the_published_models_are_the_manifest_titles():
    item = publish_models.model_item("selector", __file__, "https://example.org/selector.tar.xz")

    assert item["title"] == {"es": "El selector", "en": "The selector"}
