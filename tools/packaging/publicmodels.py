from __future__ import annotations

import os
import sys

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import transcription
from runtime import lang, vision


def names() -> list[str]:
    """The public models Airflow uses: the speech model first, then the optional ones."""
    speech = transcription.config()["multilingual"]["model"]
    small = {pack.stt["model"] for pack in map(lang.load, lang.available()) if pack.stt}
    optional = small | {vision.settings()["pointer_model"]}

    return [speech, *sorted(optional - {speech})]


def main() -> int:
    """Download every public model into the Hugging Face cache."""
    from huggingface_hub import snapshot_download

    for name in names():
        print("  ", name)
        snapshot_download(name)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
