import os

from runtime import support


def place(home, folder: str, text: str) -> str:
    path = os.path.join(home, "Library", "Application Support", folder, "settings.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)
    return path


def test_a_new_user_gets_the_freefall_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    expected = os.path.join(str(tmp_path), "Library", "Application Support", "Freefall", "settings.json")
    assert support.user_file("settings.json") == expected


def test_a_file_only_in_the_older_folder_is_still_used_where_it_is(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    legacy = place(str(tmp_path), "che", "old")

    assert support.user_file("settings.json") == legacy
    assert not os.path.exists(os.path.join(str(tmp_path), "Library", "Application Support", "Freefall"))
    assert open(legacy, encoding="utf-8").read() == "old"


def test_the_freefall_file_wins_when_both_folders_have_one(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    legacy = place(str(tmp_path), "che", "old")
    current = place(str(tmp_path), "Freefall", "new")

    assert support.user_file("settings.json") == current
    assert open(legacy, encoding="utf-8").read() == "old"
