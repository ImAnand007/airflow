from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable, Sequence

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.packaging.archives import FIXED_MTIME, archive_entries, digest_and_size
from tools.packaging.build_manifest import title_for
from tools.packaging.release import ROOT

GH = "gh"
XZ = "xz"
XZ_LEVEL = "-1"
XZ_THREADS = "-T0"
ARCHIVE_SUFFIX = ".tar.xz"
DOWNLOAD_BASE = "https://github.com"
RELEASE_FILE = os.path.join(ROOT, "data", "models.release.json")


def pack_models_into(work: str) -> dict[str, str]:
    """The packed model folders, keyed by name, written under `work`.

    The checkout's own `models/` is reached through a link so that packing writes nothing into it,
    not even the list `tools/scripts/pack_models.py` keeps there.
    """
    from tools.scripts import pack_models

    os.makedirs(os.path.join(work, "data"))
    os.symlink(os.path.join(ROOT, "models"), os.path.join(work, "models"))
    return pack_models.pack(root=work, out=os.path.join(work, "packed"),
                            stt_source_path=pack_models.stt_source())


def write_tar(folder: str, tar_path: str) -> str:
    """An uncompressed tar of a model folder's contents, at the root of the archive."""
    with tarfile.open(tar_path, "w", format=tarfile.PAX_FORMAT) as tar:
        for full, arcname in archive_entries(folder):
            info = tar.gettarinfo(full, arcname=arcname)
            info.mtime = FIXED_MTIME
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            if info.isreg():
                with open(full, "rb") as file:
                    tar.addfile(info, file)
            else:
                tar.addfile(info)
    return tar_path


def compress(tar_path: str, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """Compress a tar in place at level 1 on every core: weights barely compress."""
    completed = run([XZ, XZ_LEVEL, XZ_THREADS, "--force", tar_path], capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(f"xz refused {tar_path}: {completed.stderr.strip()}")
    return tar_path + ".xz"


def archive_model(name: str, folder: str, work: str,
                  run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """One `<name>-<sha8>.tar.xz` of a packed model folder, named after its own digest."""
    compressed = compress(write_tar(folder, os.path.join(work, f"{name}{ARCHIVE_SUFFIX}")), run=run)
    checksum, _size = digest_and_size(compressed)
    target = os.path.join(work, f"{name}-{checksum[:8]}{ARCHIVE_SUFFIX}")
    os.replace(compressed, target)
    return target


def gh_release_exists(tag: str, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> bool:
    """Whether the repository `gh` points at already holds the release."""
    return run([GH, "release", "view", tag], capture_output=True, text=True).returncode == 0


def gh_repository(run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> str:
    """`<owner>/<repo>` as `gh` itself reports it for the folder it runs in."""
    completed = run([GH, "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"],
                    capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(f"gh could not name the repository: {completed.stderr.strip()}")
    return completed.stdout.strip()


def gh_plan(tag: str, archives: Sequence[str],
            run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[list[str]]:
    """Every `gh` command a real run would make, in order: the release if missing, then the assets."""
    commands = [] if gh_release_exists(tag, run=run) else [[GH, "release", "create", tag, "--prerelease"]]
    return commands + [[GH, "release", "upload", tag, archive] for archive in archives]


def publish(tag: str, archives: Sequence[str], is_dry_run: bool,
            run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> None:
    """Print the plan for a dry run, else run it: create the release when missing, upload each asset."""
    for command in gh_plan(tag, archives, run):
        if is_dry_run:
            print(shlex.join(command))
            continue
        completed = run(command, capture_output=True, text=True)
        if completed.returncode != 0:
            raise RuntimeError(f"gh refused {shlex.join(command)}: {completed.stderr.strip()}")


def download_url(repository: str, tag: str, archive: str) -> str:
    """The absolute address an asset of the release is fetched from."""
    return f"{DOWNLOAD_BASE}/{repository}/releases/download/{tag}/{os.path.basename(archive)}"


def model_item(name: str, archive: str, url: str) -> dict:
    """The manifest entry for a published model archive."""
    checksum, size = digest_and_size(archive)
    return {"id": f"models/{name}", "kind": "archive", "url": url, "sha256": checksum, "bytes": size,
            "unpack_to": f"models/{name}", "required": True, "title": title_for(name)}


def release_document(tag: str, items: Sequence[dict]) -> dict:
    """What `data/models.release.json` holds: the tag the models live at and their manifest items."""
    return {"tag": tag, "items": list(items)}


def write_release_file(document: dict, path: str = RELEASE_FILE) -> str:
    """Write the release file, one key per line, and return the path written."""
    with open(path, "w", encoding="utf-8") as file:
        json.dump(document, file, indent=1)
        file.write("\n")
    return path


def main(argv: Sequence[str] | None = None, packer: Callable[[str], dict[str, str]] = pack_models_into,
         run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
         release_file: str = RELEASE_FILE) -> int:
    parser = argparse.ArgumentParser(prog="python tools/packaging/publish_models.py",
                                     description="Pack the models, upload them to a release and list them.")
    parser.add_argument("--tag", required=True, help="the GitHub release the models are assets of")
    parser.add_argument("--dry-run", action="store_true", help="print every command and write nothing")
    arguments = parser.parse_args(argv)

    work = tempfile.mkdtemp(prefix="freefall-models-")
    try:
        folders = packer(work)
        if not folders:
            print("no models were packed: nothing to publish", file=sys.stderr)
            return 1

        archived = [(name, archive_model(name, folder, work, run=run)) for name, folder in sorted(folders.items())]
        publish(arguments.tag, [archive for _name, archive in archived], arguments.dry_run, run=run)
        if arguments.dry_run:
            return 0

        repository = gh_repository(run=run)
        items = [model_item(name, archive, download_url(repository, arguments.tag, archive))
                 for name, archive in archived]
        path = write_release_file(release_document(arguments.tag, items), release_file)
    except (OSError, RuntimeError) as error:
        print(f"the models could not be published: {error}", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)

    print(f"release  {path}   {len(items)} items")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
