from __future__ import annotations

import io
import json
from pathlib import Path

import httpx
import pytest

from runtime import preferences, server, vendors, wire
from runtime.providers import registry

SECRET_MARKER = "synthetic-key-value-9f1c"


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


@pytest.fixture
def settings_path(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setenv("FREEFALL_SETTINGS", str(path))
    monkeypatch.setenv("FREEFALL_CLOUD", "off")
    return path


def test_the_new_settings_round_trip_through_a_settings_record():
    record = wire.decode('{"v":1,"type":"settings","settings":{"language":"auto","activation":"hold",'
                         '"hold_key":"right_option","cloud":"auto","account":"auto","mode":"guide",'
                         '"speak_replies":false,"conversation":"openai","look_always":false}}')

    assert record.settings.mode == "guide" and record.settings.speak_replies is False
    assert record.settings.conversation == "openai" and record.settings.look_always is False
    assert wire.decode(wire.encode(record)) == record


def test_the_new_settings_round_trip_through_a_change():
    record = wire.decode('{"v":1,"type":"settings_set","changes":{"mode":"guide","speak_replies":false,'
                         '"conversation":"gemini","look_always":false}}')

    assert record == wire.SettingsSet(wire.Changes(mode="guide", speak_replies=False,
                                                   conversation="gemini", look_always=False))
    assert wire.decode(wire.encode(record)) == record


def test_a_settings_record_without_the_new_fields_reads_the_defaults():
    record = wire.decode('{"v":1,"type":"settings","settings":{"language":"auto","activation":"hold",'
                         '"hold_key":"right_option","cloud":"auto","account":"auto"}}')
    settings = record.settings

    assert (settings.mode, settings.speak_replies, settings.conversation, settings.look_always) == (
        "act", True, "off", True)
    assert settings.conversation_failed is None


def test_the_transient_conversation_failure_flag_round_trips_through_a_settings_record():
    record = wire.decode('{"v":1,"type":"settings","settings":{"language":"auto","activation":"hold",'
                         '"hold_key":"right_option","cloud":"auto","account":"auto",'
                         '"conversation":"gemini","conversation_failed":true}}')

    assert record.settings.conversation == "gemini"
    assert record.settings.conversation_failed is True
    assert wire.decode(wire.encode(record)) == record


def test_the_transient_conversation_failure_flag_is_omitted_when_unset():
    record = wire.SettingsChanged(wire.Settings(conversation="gemini"))

    assert "conversation_failed" not in json.loads(wire.encode(record))["settings"]


def test_an_account_accepts_a_vendor_name_and_a_vendor_model_spec():
    for account in ("auto", "none", "key", "gemini", "key:deepseek/deepseek-v4.1-flash-1214"):
        record = wire.decode(json.dumps({"v": 1, "type": "settings_set", "changes": {"account": account}}))

        assert record.changes.account == account


@pytest.mark.parametrize("account", [*registry.accounts(), "claude", "chatgpt"])
def test_every_registry_account_and_program_is_accepted(account: str):
    record = wire.decode(json.dumps({"v": 1, "type": "settings_set", "changes": {"account": account}}))

    assert record.changes.account == account


@pytest.mark.parametrize("account", ["bogus", "key:", "key: two words", "unknown:model"])
def test_an_account_that_names_no_vendor_is_rejected(account: str):
    with pytest.raises(wire.WireError):
        wire.decode(json.dumps({"v": 1, "type": "settings_set", "changes": {"account": account}}))


def test_the_key_and_model_records_round_trip():
    records = (
        wire.decode('{"v":1,"type":"key_set","vendor":"key","value":"sk-x"}'),
        wire.decode('{"v":1,"type":"models_list","vendor":"key"}'),
        wire.decode('{"v":1,"type":"models","vendor":"key","ids":["a/b"]}'),
    )

    assert records[0] == wire.KeySet("key", "sk-x")
    assert records[1] == wire.ModelsList("key")
    assert records[2] == wire.Models("key", ("a/b",))
    for record in records:
        assert wire.decode(wire.encode(record)) == record


def test_an_old_settings_file_reads_the_new_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"mode": "wake", "background": True}), encoding="utf-8")

    preferences.load(str(path))

    assert preferences.mode() == "act" and preferences.speak_replies() is True
    assert preferences.conversation() == "off" and preferences.look_always() is True


def test_new_preferences_survive_a_save_and_a_reload(tmp_path):
    path = tmp_path / "settings.json"

    preferences.save(preferences.Preferences(mode="guide", speak_replies=False,
                                             conversation="gemini", look_always=False), str(path))
    reloaded = preferences.load(str(path))

    assert reloaded.mode == "guide" and reloaded.speak_replies is False
    assert reloaded.conversation == "gemini" and reloaded.look_always is False


def test_an_unknown_mode_or_backend_in_the_file_reads_the_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"mode": "sleep", "conversation": "skype"}), encoding="utf-8")

    preferences.load(str(path))

    assert preferences.mode() == "act" and preferences.conversation() == "off"


def test_the_store_reports_the_new_settings(settings_path):
    store = server.SettingsStore()

    answer = store.apply(wire.Changes(mode="guide", speak_replies=False,
                                      conversation="gemini", look_always=False))

    assert answer.mode == "guide" and answer.speak_replies is False
    assert answer.conversation == "gemini" and answer.look_always is False
    assert server.SettingsStore().read().conversation == "gemini"


def test_a_conversation_failure_keeps_the_saved_preference_and_flags_output(settings_path):
    preferences.save(preferences.Preferences(conversation="gemini"), str(settings_path))
    store = server.SettingsStore()
    output = io.StringIO()
    instance = server.Server(lambda **options: None, [], output, settings=store)

    instance._on_event("conversation_failed", {"conversation": "gemini", "message": "unavailable"})

    records = [wire.decode(line) for line in output.getvalue().splitlines()]
    assert server.SettingsStore().read().conversation == "gemini"
    assert preferences.load(str(settings_path)).conversation == "gemini"
    assert isinstance(records[1], wire.SettingsChanged)
    assert records[1].settings.conversation == "gemini"
    assert records[1].settings.conversation_failed is True


class _FakeStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def __call__(self, variable: str, value: str) -> bool:
        self.calls.append((variable, value))
        return True


def _serve(line: str, **kwargs: object) -> tuple[str, str]:
    output = io.StringIO()
    errors = io.StringIO()
    instance = server.Server(lambda **options: object(), iter([line]), output, error_writer=errors,
                             settings=object(), presence=lambda: None, **kwargs)
    instance.serve()
    return output.getvalue(), errors.getvalue()


def test_key_set_stores_the_key_and_answers_with_fresh_accounts(tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in ("HOME", "USERPROFILE", "APPDATA"):
        monkeypatch.setenv(variable, str(tmp_path))

    stored = _FakeStore()

    output, errors = _serve(json.dumps({"v": 1, "type": "key_set", "vendor": "key", "value": SECRET_MARKER}),
                            store_key=stored, accounts_source=lambda: wire.Accounts(True, False, True))

    assert stored.calls == [("OPENROUTER_API_KEY", SECRET_MARKER)]
    assert wire.decode(output.strip()) == wire.AccountsChanged(wire.Accounts(True, False, True))
    assert SECRET_MARKER not in output and SECRET_MARKER not in errors


@pytest.mark.parametrize("value", ["", "line one\nline two"])
def test_key_set_rejects_a_value_that_is_not_one_line(value: str):
    stored = _FakeStore()

    output, _ = _serve(json.dumps({"v": 1, "type": "key_set", "vendor": "key", "value": value}),
                       store_key=stored, accounts_source=lambda: wire.Accounts(False, False, False))

    assert stored.calls == []
    assert isinstance(wire.decode(output.strip()), wire.Error)


def test_key_set_rejects_an_unknown_vendor():
    stored = _FakeStore()

    output, _ = _serve(json.dumps({"v": 1, "type": "key_set", "vendor": "nope", "value": "sk-x"}),
                       store_key=stored, accounts_source=lambda: wire.Accounts(False, False, False))

    assert stored.calls == []
    assert isinstance(wire.decode(output.strip()), wire.Error)


def test_key_set_rejects_a_vendor_whose_key_lives_nowhere():
    stored = _FakeStore()

    output, _ = _serve(json.dumps({"v": 1, "type": "key_set", "vendor": "claude", "value": "sk-x"}),
                       store_key=stored, accounts_source=lambda: wire.Accounts(False, False, False))

    assert stored.calls == []
    assert isinstance(wire.decode(output.strip()), wire.Error)


def test_a_store_that_refuses_answers_an_error_without_the_key():
    output, errors = _serve(json.dumps({"v": 1, "type": "key_set", "vendor": "key", "value": SECRET_MARKER}),
                            store_key=lambda variable, value: False,
                            accounts_source=lambda: wire.Accounts(False, False, False))

    assert isinstance(wire.decode(output.strip()), wire.Error)
    assert SECRET_MARKER not in output and SECRET_MARKER not in errors


def test_models_list_answers_with_the_vendors_menu():
    output, _ = _serve('{"v":1,"type":"models_list","vendor":"key"}',
                       model_ids=lambda vendor: ("a/b", "c/d"))

    assert wire.decode(output.strip()) == wire.Models("key", ("a/b", "c/d"))


def test_models_list_answers_from_discovery_through_a_fake_transport(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "vendor-model"}]})

    client = httpx.Client(transport=httpx.MockTransport(respond))
    sent: list[object] = []
    vendors.list_models(wire.ModelsList("groq"), sent.append, client=client, folder=tmp_path)

    assert sent == [wire.Models("groq", ("vendor-model",))]


def test_models_list_for_a_known_vendor_falls_back_to_the_shipped_menu(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="no")

    client = httpx.Client(transport=httpx.MockTransport(respond))
    output, _ = _serve('{"v":1,"type":"models_list","vendor":"key"}',
                       model_ids=lambda vendor: vendors.model_ids(vendor, client=client, folder=tmp_path))

    record = wire.decode(output.strip())
    assert isinstance(record, wire.Models) and record.ids


def test_models_list_for_an_unknown_vendor_is_empty():
    output, _ = _serve('{"v":1,"type":"models_list","vendor":"nope"}')

    assert wire.decode(output.strip()) == wire.Models("nope", ())


def test_the_catalogue_reports_each_vendors_key_and_availability():
    entries = {vendor.name: vendor for vendor in vendors.catalogue({"key": True, "groq": True})}

    assert entries["key"].usable is True and entries["key"].key_env == "OPENROUTER_API_KEY"
    assert entries["groq"].usable is True and entries["groq"].key_env == "GROQ_API_KEY"
    assert entries["anthropic"].usable is False and entries["anthropic"].key_env == "ANTHROPIC_API_KEY"
    assert entries["local"].local is True and entries["local"].key_env is None
    assert entries["claude"].usable is False and entries["claude"].local is False


@pytest.mark.parametrize("account", ["ollama:Qwen3:30B-Instruct", "openrouter:OpenAI/GPT-Case"])
def test_an_explicit_model_with_case_and_tags_round_trips_through_the_wire(account: str) -> None:
    record = wire.decode(json.dumps({"v": 1, "type": "settings_set",
                                     "changes": {"account": account, "cloud": "auto"}}))

    assert record.changes.account == account
    assert wire.decode(wire.encode(record)) == record


@pytest.mark.parametrize("account", ["ollama:Qwen3:30B-Instruct", "openrouter:OpenAI/GPT-Case"])
def test_saving_an_explicit_model_keeps_its_vendor_tag_case_and_tags(settings_path, account: str) -> None:
    saved = server.SettingsStore().apply(wire.Changes(account=account, cloud="auto"))

    assert saved.account == account
    assert json.loads(settings_path.read_text(encoding="utf-8"))["account"] == account
