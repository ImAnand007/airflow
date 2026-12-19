import json
import os
import re
import subprocess
from collections.abc import Callable, Mapping

from tools.packaging.publish_models import download_url

GitHub = Callable[[str], object]
REPOSITORY_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*")


def github_metadata(endpoint: str) -> object:
    """Read only release or repository metadata through the workflow's GitHub CLI."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise OSError("GitHub metadata checks require the release workflow")

    response = subprocess.run(["gh", "api", endpoint], check=True, capture_output=True, timeout=30)

    return json.loads(response.stdout)


def publication_problems(document: Mapping[str, object], repository: str, github: GitHub) -> list[str]:
    """Compare a locally validated release with the public assets in this repository."""
    if not REPOSITORY_PATTERN.fullmatch(repository):
        return ["missing or invalid GITHUB_REPOSITORY"]

    tag = document["tag"]
    models = document["items"]
    if not isinstance(tag, str) or not isinstance(models, list):
        return ["invalid release document"]

    try:
        project = github(f"repos/{repository}")
        if not isinstance(project, dict) or project.get("visibility") != "public":
            return ["the model repository is not public"]

        release = github(f"repos/{repository}/releases/tags/{tag}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return [f"could not verify the published GitHub release {tag}"]

    if not isinstance(release, dict) or release.get("draft") is not False or release.get("tag_name") != tag:
        return [f"no published GitHub release for {tag}"]

    assets = release.get("assets")
    if not isinstance(assets, list):
        return [f"missing GitHub asset metadata for {tag}"]

    base = download_url(repository, tag, "")

    return [f"{model['id']} has no matching published archive (url, bytes, sha256)"
            for model in models if not model["url"].startswith(base) or not _has_archive(model, assets)]


def _has_archive(model: Mapping[str, object], assets: list[object]) -> bool:
    return any(
        isinstance(asset, dict)
        and asset.get("state") == "uploaded"
        and asset.get("browser_download_url") == model["url"]
        and type(asset.get("size")) is int
        and asset["size"] == model["bytes"]
        and asset.get("digest") == f"sha256:{model['sha256']}"
        for asset in assets
    )
