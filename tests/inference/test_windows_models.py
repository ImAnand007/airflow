import os

import pytest

from runtime import models


WINDOWS_ONLY = pytest.mark.skipif(os.name != "nt", reason="LOCALAPPDATA is read on Windows")


@WINDOWS_ONLY
def test_windows_model_folder_stays_under_localappdata(monkeypatch: pytest.MonkeyPatch) -> None:
    local_app_data = r"C:\Users\example\AppData\Local"
    monkeypatch.delenv("FREEFALL_MODELS", raising=False)
    monkeypatch.delenv("CHE_MODELS", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", local_app_data)

    assert models.home() == os.path.join(local_app_data, "Freefall", "models")
    assert models.legacy_home() == os.path.join(local_app_data, "che", "models")
