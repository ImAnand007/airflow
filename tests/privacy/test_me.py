"""The user's own data: masking a spoken password, filling and hiding placeholders, and what the
executor is allowed to type. Fakes only: no Mac, no keys, no network (AGENTS.md rules 1 and 2)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime import keys as keys_mod
from runtime import me
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, Executor
from runtime.safety import AllowAll, StopFlag

from tests.support.providers_fakes import FakeProcess, FakeRunner


@pytest.fixture(autouse=True)
def no_me(monkeypatch):
    """Every test starts with no file: the ones that need one point FREEFALL_ME at it."""
    monkeypatch.delenv("FREEFALL_ME", raising=False)
    monkeypatch.delenv("CHE_ME", raising=False)
    me.reload()
    yield
    monkeypatch.delenv("FREEFALL_ME", raising=False)
    monkeypatch.delenv("CHE_ME", raising=False)
    me.reload()


# --------------------------------------------------------------------- masking a spoken password

def test_a_password_said_in_spanish_becomes_a_placeholder():
    assert me.mask_secrets("la contraseña es hunter2", "es") == ("la contraseña es {secret.1}", ["hunter2"])


def test_a_password_said_in_english_becomes_a_placeholder():
    assert me.mask_secrets("the password is hunter2", "en") == ("the password is {secret.1}", ["hunter2"])


def test_a_colon_between_the_word_and_the_value_is_skipped():
    assert me.mask_secrets("password: hunter2", "en") == ("password: {secret.1}", ["hunter2"])
    assert me.mask_secrets("password:hunter2", "en") == ("password:{secret.1}", ["hunter2"])


def test_a_quoted_password_is_taken_as_one_span():
    assert me.mask_secrets('password is "hunter 2"', "en") == ("password is {secret.1}", ["hunter 2"])


def test_a_trailing_period_stays_out_of_the_secret():
    assert me.mask_secrets("my password is hunter2.", "en") == ("my password is {secret.1}.", ["hunter2"])


def test_two_secrets_are_numbered_in_the_order_they_were_said():
    masked, secrets = me.mask_secrets("la contraseña es hunter2 y el pin es 4321", "es")
    assert masked == "la contraseña es {secret.1} y el pin es {secret.2}"
    assert secrets == ["hunter2", "4321"]


def test_nothing_is_masked_without_a_secret_word():
    assert me.mask_secrets("abrí Safari y buscá zapatillas", "es") == ("abrí Safari y buscá zapatillas", [])


def test_an_empty_quoted_value_is_not_a_secret():
    assert me.mask_secrets('password is ""', "en") == ('password is ""', [])


# --------------------------------------------------------------------- fill, hide and the file

def test_fill_and_hide_round_trip():
    vault = me.Vault(profile_data={"email": "ada.prueba@example.com"}, secrets=["hunter2"])

    assert vault.fill('type #5 "{me.email}"') == ('type #5 "ada.prueba@example.com"', False)
    assert vault.fill('type #5 "{secret.1}"') == ('type #5 "hunter2"', True)
    assert vault.hide('type #5 "ada.prueba@example.com"') == 'type #5 "{me.email}"'
    assert vault.hide('type #5 "hunter2"') == 'type #5 "{secret.1}"'


def test_hide_is_case_insensitive_for_the_email_and_the_username():
    vault = me.Vault(profile_data={"email": "Ada.Prueba@example.com", "username": "adaprueba"})

    assert vault.hide("SENT ADA.PRUEBA@EXAMPLE.COM") == "SENT {me.email}"
    assert vault.hide("user ADAPRUEBA here") == "user {me.username} here"


def test_a_profile_value_shorter_than_four_characters_is_not_hidden():
    assert me.Vault(profile_data={"zip": "12"}).hide("code 12 here") == "code 12 here"


def test_fill_raises_missing_for_an_unknown_placeholder():
    vault = me.Vault(profile_data={"email": "a@b.c"}, secrets=["hunter2"])

    with pytest.raises(me.Missing) as caught:
        vault.fill("{me.unknown}")
    assert caught.value.name == "me.unknown"

    with pytest.raises(me.Missing) as caught:
        vault.fill("{secret.9}")
    assert caught.value.name == "secret.9"


def test_renumber_keeps_a_remembered_secret_number():
    vault = me.Vault(secrets=["aaa"])
    vault.remember(["bbb"])

    assert vault.renumber("{secret.1} and {secret.2}", ["bbb", "aaa"]) == "{secret.2} and {secret.1}"


def test_keys_lists_names_only_and_a_missing_file_has_none(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ME", str(tmp_path / "me.yaml"))
    me.reload()
    assert me.keys() == []

    (tmp_path / "me.yaml").write_text("name: Ada Prueba\nemail: ada.prueba@example.com\n", encoding="utf-8")
    me.reload()
    assert me.keys() == ["name", "email"]
    assert me.profile()["email"] == "ada.prueba@example.com"


def test_a_profile_only_in_the_older_folder_is_still_read(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    legacy = tmp_path / "Library" / "Application Support" / "che" / "me.yaml"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("name: Ada Prueba\n", encoding="utf-8")
    me.reload()

    assert me.path() == str(legacy)
    assert me.profile() == {"name": "Ada Prueba"}


def test_a_numeric_value_is_read_as_its_text(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ME", str(tmp_path / "me.yaml"))
    (tmp_path / "me.yaml").write_text("phone: 1234\n", encoding="utf-8")
    me.reload()
    assert me.profile() == {"phone": "1234"}


def test_the_shipped_example_is_an_invented_person(monkeypatch):
    from runtime.axtree import ROOT
    import os

    monkeypatch.setenv("CHE_ME", os.path.join(ROOT, "data", "eval", "me.example.yaml"))
    me.reload()
    assert me.keys() == ["name", "first_name", "last_name", "email", "username", "phone", "birthday", "city"]
    assert me.profile()["email"] == "ada.prueba@example.com"


# --------------------------------------------------------------------- what the executor types

class FakeAX:
    AS = None

    def __init__(self, live=None):
        self.live = live or {}

    def attrs(self, handle, names):
        return dict(self.live.get(handle, {}))

    def set_attr(self, handle, name, value):
        return 0


class FakeReader:
    def __init__(self, live=None):
        self.ax = FakeAX(live)

    def front(self):
        return {"name": "App", "bundle_id": "app", "pid": 1}

    def pump(self, seconds=0.0):
        pass


class NoSecureInput(Executor):
    _secure = staticmethod(lambda: False)


def typing(monkeypatch, live, elements):
    recorded: list[str] = []
    monkeypatch.setattr(keys_mod, "type_text", lambda text, **kw: recorded.append(text) or True)
    pointer = SimpleNamespace(glide_to=lambda *args, **kwargs: True)
    monkeypatch.setattr("runtime.executor.time.sleep", lambda seconds: None)
    snapshot = Snapshot(app={"name": "App", "bundle_id": "app", "pid": 1}, elements=list(elements))
    return NoSecureInput(FakeReader(live), AllowAll(), StopFlag(), input_device=pointer), snapshot, recorded


def text_field(handle="h1", label="Email", secure=False):
    return Element(id=1, role="AXTextField", kind="securefield" if secure else "textfield",
                   label=label, secure=secure, handle=handle)


def test_a_profile_value_is_typed_into_any_field(monkeypatch):
    ex, snap, recorded = typing(monkeypatch, {"h1": {"AXRole": "AXTextField", "AXTitle": "Email"}},
                                [text_field()])
    ex.vault = me.Vault(profile_data={"email": "ada.prueba@example.com"})

    result = ex.run(parse_line('type #1 "{me.email}"'), snap, "es")

    assert result.status == DONE and recorded == ["ada.prueba@example.com"]
    assert result.action == 'type #1 "{me.email}"'               # the line keeps the placeholder


def test_a_password_is_never_typed_outside_a_password_field(monkeypatch):
    ex, snap, recorded = typing(monkeypatch, {"h1": {"AXRole": "AXTextField", "AXTitle": "Email"}},
                                [text_field()])
    ex.vault = me.Vault(secrets=["hunter2"])

    result = ex.run(parse_line('type #1 "{secret.1}"'), snap, "es")

    assert result.status == FAILED and result.detail == "a password is only typed into a password field"
    assert recorded == []
    assert "hunter2" not in result.action and "hunter2" not in result.detail


def test_a_password_is_typed_into_a_password_field(monkeypatch):
    live = {"h1": {"AXRole": "AXTextField", "AXTitle": "Contraseña"}}
    ex, snap, recorded = typing(monkeypatch, live, [text_field(label="Contraseña", secure=True)])
    ex.vault = me.Vault(secrets=["hunter2"])

    result = ex.run(parse_line('type #1 "{secret.1}"'), snap, "es")

    assert result.status == DONE and recorded == ["hunter2"]
    assert result.action == 'type #1 "{secret.1}"'


def test_an_unknown_profile_placeholder_fails_with_nothing_typed(monkeypatch):
    ex, snap, recorded = typing(monkeypatch, {"h1": {"AXRole": "AXTextField", "AXTitle": "Email"}},
                                [text_field()])
    ex.vault = me.Vault(profile_data={})

    result = ex.run(parse_line('type #1 "{me.email}"'), snap, "es")

    assert result.status == FAILED
    assert result.detail == "nothing is known for {me.email}: add it to me.yaml"
    assert recorded == []


def test_a_missing_password_placeholder_fails_with_nothing_typed(monkeypatch):
    ex, snap, recorded = typing(monkeypatch, {"h1": {"AXRole": "AXTextField", "AXTitle": "Contraseña"}},
                                [text_field(label="Contraseña", secure=True)])
    ex.vault = me.Vault(profile_data={"email": "a@b.c"})

    result = ex.run(parse_line('type #1 "{secret.2}"'), snap, "es")

    assert result.status == FAILED and result.detail == "no password was said"
    assert recorded == []


def test_a_planner_reached_through_a_subscription_is_given_names_and_never_values():
    # The planner behind a Claude or ChatGPT account is a cloud model like the one behind a key.
    from runtime.providers.program import ProgramBrain

    class Parser:
        def __init__(self, call):
            self.finished = False

        def feed(self, raw):
            return raw

    process = FakeProcess(lines=["done\n"])
    runner = FakeRunner(process)
    brain = ProgramBrain("claude", "model", lambda system, request: [request], Parser, runner, ".", 5.0, True)
    brain.vault = me.Vault({"email": "ada.prueba@example.com"}, ["hunter2"])

    plan = brain.plan("es", "entrá con ada.prueba@example.com y la contraseña hunter2", None, [])
    actions = [action.line() for action in plan]

    assert actions == ["done"]
    assert process.stopped is True
    sent = [" ".join(arguments) for arguments, _, _ in runner.calls]
    assert sent and "{me.email}" in sent[0] and "{secret.1}" in sent[0]
    assert "ada.prueba@example.com" not in sent[0] and "hunter2" not in sent[0]
