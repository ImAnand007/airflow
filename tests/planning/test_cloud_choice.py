"""Whether complex requests may go to the cloud is the user's choice, never an accident."""
import json

from runtime import cloud


def _file(tmp_path, data=None):
    p = tmp_path / "settings.json"
    if data is not None:
        p.write_text(json.dumps(data), encoding="utf-8")
    return str(p)


def test_nothing_chosen_and_no_stored_key_means_local_only(tmp_path):
    assert cloud.allowed(environ={}, path=_file(tmp_path), key_stored=lambda: False) is False


def test_a_key_in_the_environment_alone_is_not_consent(tmp_path):
    env = {"OPENROUTER_API_KEY": "sk-or-something"}
    assert cloud.allowed(environ=env, path=_file(tmp_path), key_stored=lambda: False) is False


def test_a_key_stored_on_purpose_is_consent_until_the_user_says_otherwise(tmp_path):
    path = _file(tmp_path)
    assert cloud.allowed(environ={}, path=path, key_stored=lambda: True) is True
    cloud.choose(False, path)
    assert cloud.allowed(environ={}, path=path, key_stored=lambda: True) is False


def test_the_menu_choice_is_kept_with_the_other_settings(tmp_path):
    path = _file(tmp_path, {"mode": "wake", "hold_key": "right_option"})
    cloud.choose(True, path)
    data = json.loads(open(path, encoding="utf-8").read())
    assert data == {"mode": "wake", "hold_key": "right_option", "cloud": True}
    assert cloud.allowed(environ={}, path=path, key_stored=lambda: False) is True


def test_the_environment_decides_when_it_is_set(tmp_path):
    path = _file(tmp_path, {"cloud": True})
    assert cloud.allowed(environ={"FREEFALL_CLOUD": "0"}, path=path, key_stored=lambda: True) is False
    assert cloud.allowed(environ={"FREEFALL_CLOUD": "1"}, path=_file(tmp_path / ".."), key_stored=lambda: False) is True


def test_not_knowing_is_a_no(tmp_path):
    def boom():
        raise OSError("keychain locked")
    assert cloud.allowed(environ={}, path=_file(tmp_path), key_stored=boom) is False


def test_naming_an_account_is_consent_even_without_a_key(tmp_path):
    path = _file(tmp_path, {"account": "claude"})
    assert cloud.allowed(environ={}, path=path, key_stored=lambda: False) is True
    assert cloud.allowed(environ={"FREEFALL_PLANNER": "chatgpt"}, path=_file(tmp_path),
                         key_stored=lambda: False) is True


def test_none_or_auto_without_a_key_stays_local(tmp_path):
    assert cloud.allowed(environ={}, path=_file(tmp_path, {"account": "none"}),
                         key_stored=lambda: False) is False
    assert cloud.allowed(environ={}, path=_file(tmp_path), key_stored=lambda: False) is False


def test_saving_the_activation_settings_keeps_the_cloud_choice(tmp_path):
    from runtime.activation import load_settings, save_settings
    path = _file(tmp_path, {"cloud": True, "mode": "hold"})
    s = load_settings(path)
    s.mode = "always"
    save_settings(s, path)
    assert cloud.chosen(path) is True and load_settings(path).mode == "always"


def test_the_account_is_the_one_the_user_named(tmp_path):
    path = _file(tmp_path, {"account": "Claude"})
    assert cloud.planner_name(environ={}, path=path) == "claude"
    assert cloud.planner_name(environ={"FREEFALL_PLANNER": "chatgpt"}, path=path) == "chatgpt"
    assert cloud.planner_name(environ={}, path=_file(tmp_path / "..")) == "auto"


def test_the_older_planner_setting_and_name_are_read_as_aliases(tmp_path):
    assert cloud.planner_name(environ={}, path=_file(tmp_path, {"planner": "openrouter"})) == "key"
    assert cloud.planner_name(environ={}, path=_file(tmp_path, {"planner": "codex"})) == "chatgpt"
    assert cloud.planner_name(environ={"CHE_PLANNER": "claude"}, path=_file(tmp_path)) == "claude"


def test_the_new_variable_decides_over_the_older_one(tmp_path):
    both = {"FREEFALL_CLOUD": "0", "CHE_CLOUD": "1"}

    assert cloud.allowed(environ=both, path=_file(tmp_path), key_stored=lambda: True) is False
    assert cloud.allowed(environ={"CHE_CLOUD": "0"}, path=_file(tmp_path), key_stored=lambda: True) is False


def test_an_unknown_account_is_an_error_and_not_another_planner(tmp_path):
    import pytest
    from runtime.planner import BrainError
    with pytest.raises(BrainError):
        cloud.planner(environ={"FREEFALL_PLANNER": "nobody"}, path=_file(tmp_path))


def test_the_account_is_kept_and_read_back(tmp_path):
    from runtime import cloud
    path = str(tmp_path / "settings.json")
    cloud.choose(True, path)
    cloud.choose_account("claude", path)
    assert cloud.planner_name(environ={}, path=path) == "claude"
    assert cloud.chosen(path) is True                      # the other choice is left as it was


def test_an_account_that_does_not_exist_is_refused(tmp_path):
    import pytest

    from runtime import cloud
    with pytest.raises(ValueError):
        cloud.choose_account("unknown", str(tmp_path / "settings.json"))


def test_a_vendor_model_spec_is_saved_and_read_back_with_its_model_case(tmp_path):
    path = str(tmp_path / "settings.json")
    cloud.choose_account("groq:Llama-3.3-70B", path)

    assert cloud.planner_name(environ={}, path=path) == "groq:Llama-3.3-70B"
    assert cloud.allowed(environ={}, path=path, key_stored=lambda: False) is True


def test_a_spec_for_an_unknown_vendor_is_refused(tmp_path):
    import pytest

    from runtime import cloud
    with pytest.raises(ValueError):
        cloud.choose_account("nobody:some-model", str(tmp_path / "settings.json"))


def test_mac_does_not_enable_cloud_just_because_a_key_exists(tmp_path):
    environment = {"FREEFALL_REQUIRE_ACCOUNT_CHOICE": "1"}
    path = _file(tmp_path)
    assert not cloud.allowed(environment, path, key_stored=lambda: True)
    cloud.choose_account("claude", path)
    assert cloud.allowed(environment, path, key_stored=lambda: False)
    cloud.choose_account("none", path, enabled=False)
    assert not cloud.allowed(environment, path, key_stored=lambda: True)


def test_an_explicit_local_model_keeps_its_case_and_tags_from_settings_and_environment(tmp_path):
    account = "ollama:Qwen3:30B-Instruct"
    path = _file(tmp_path)
    cloud.choose_account(account, path)

    assert cloud.planner_name(environ={}, path=path) == account
    assert cloud.allowed(environ={}, path=path, key_stored=lambda: False) is True
    assert cloud.planner_name(environ={"FREEFALL_PLANNER": account}, path=path) == account


def test_an_explicit_openrouter_model_keeps_its_vendor_tag_and_case(tmp_path):
    account = "openrouter:openai/GPT-Case-Model"
    path = _file(tmp_path)
    cloud.choose_account(account, path)

    assert cloud.planner_name(environ={}, path=path) == account
    assert cloud.allowed(environ={}, path=path, key_stored=lambda: False) is True
    assert cloud.planner_name(environ={"FREEFALL_PLANNER": account}, path=path) == account
