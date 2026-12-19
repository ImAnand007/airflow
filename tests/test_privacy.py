"""Privacy defaults: fail-closed local brains, payload-free logs, private serialization and a
training export that checks every serialized field before writing. Fakes only: no Mac, no
network and no real models (AGENTS.md rules 1 and 2)."""
from __future__ import annotations

import builtins
import json
import re

import pytest

import runtime.planner as planner
import runtime.secrets as secrets
import runtime.session as S
import action as selector
from runtime.actions import parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Executor
from runtime.planner import BrainError, Call, ChatBrain, user_message
from runtime.safety import AllowAll, StopFlag
from runtime.session import Report, Session
from training import public as pub


# --------------------------------------------------------------------- fail closed local
def test_missing_local_model_and_no_config_does_no_http(monkeypatch):
    monkeypatch.delenv("FREEFALL_BRAIN", raising=False)
    monkeypatch.delenv("CHE_BRAIN", raising=False)
    monkeypatch.setattr(selector, "trained", lambda: False)
    created = []

    class NoClient:
        def __init__(self, *a, **k):
            created.append((a, k))
            raise AssertionError("httpx.Client must not be constructed")

    monkeypatch.setattr(planner.httpx, "Client", NoClient)
    with pytest.raises(BrainError):
        selector.make()
    with pytest.raises(BrainError):
        selector.make("auto")
    with pytest.raises(BrainError):
        selector.make("mlx")
    with pytest.raises(BrainError):
        ChatBrain()
    with pytest.raises(BrainError):
        ChatBrain.from_env()
    assert created == []


def test_explicit_cloud_provider_is_still_an_opt_in(monkeypatch):
    monkeypatch.setenv("FREEFALL_BRAIN", "openrouter")
    monkeypatch.setattr(secrets, "get", lambda name: "test-key")
    streams = []

    class FakeClient:
        def __init__(self, *a, **k):
            self.timeout = k.get("timeout")

        def stream(self, *a, **k):
            streams.append((a, k))

    monkeypatch.setattr(planner.httpx, "Client", FakeClient)
    brain = ChatBrain.from_env()
    assert brain.cloud is True and brain.provider == "openrouter"
    assert streams == []                       # constructing a brain makes no network call


# --------------------------------------------------------------------- payload-free logs
def test_default_session_log_has_timings_and_outcomes_but_no_payload(monkeypatch, tmp_path):
    monkeypatch.delenv("FREEFALL_LOG", raising=False)
    monkeypatch.delenv("CHE_LOG", raising=False)
    log = tmp_path / "session.jsonl"
    monkeypatch.setattr(S, "LOG", str(log))
    rep = Report(
        lang="es", transcript="escribí mi clave secreta",
        actions=[{"line": 'type #1 "mi clave secreta"', "status": DONE, "detail": "valor del campo privado",
                   "fallback": None, "risk": None, "ms": 3.0, "t": 1.0}],
        brain_calls=[{"provider": "fake", "model": "fake", "text": "texto generado privado",
                      "ms_total": 4.0, "cost_usd": 0.0}],
        repeated='open_url "https://privado.example/clave"', answer="respuesta privada",
        error='fallo "texto privado"', finished=True, ms_total=10.0,
    )
    Session(object(), object(), object())._write(rep)
    raw = log.read_text(encoding="utf-8")
    for secret in ("mi clave secreta", "valor del campo privado", "texto generado privado",
                   "privado.example", "respuesta privada", "texto privado"):
        assert secret not in raw
    row = json.loads(raw.splitlines()[0])
    assert row["transcript"] == "" and row["answer"] == ""
    assert row["actions"][0]["line"] == 'type #1 "…"'
    assert row["actions"][0]["detail"] == ""
    assert "text" not in row["brain_calls"][0]
    assert row["ms_total"] == 10.0 and row["actions"][0]["status"] == DONE


def test_full_log_keeps_words_only_when_explicitly_requested(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOG", "full")
    log = tmp_path / "session.jsonl"
    monkeypatch.setattr(S, "LOG", str(log))
    rep = Report(lang="es", transcript="abrí notas", actions=[{"line": 'type #1 "hola"', "status": DONE,
                                                                "detail": "hola", "ms": 1.0, "t": 0.0}])
    Session(object(), object(), object())._write(rep)
    raw = log.read_text(encoding="utf-8")
    assert "abrí notas" in raw and "hola" in raw


def test_the_older_variable_still_asks_for_the_full_log(monkeypatch):
    monkeypatch.delenv("FREEFALL_LOG", raising=False)
    monkeypatch.setenv("CHE_LOG", "full")

    assert S.keep_words() is True


def test_the_log_callback_also_gets_redacted_lines(monkeypatch):
    monkeypatch.delenv("FREEFALL_LOG", raising=False)
    monkeypatch.delenv("CHE_LOG", raising=False)
    snap = Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1},
                    elements=[Element(1, "AXTextField", "textfield", "Campo", handle="h")])

    class Brain:
        cloud = False

        def __init__(self):
            self.last = Call()

        def plan(self, lang, transcript, snap, history):
            self.last = Call(provider="fake", model="fake")
            yield from parse('type #1 "mi clave secreta"\ndone')

    class Reader:
        def pump(self, s):
            pass

    class FakeExecutor:
        def __init__(self):
            self.stop, self.dry_run = StopFlag(), True

        def run(self, action, snap, lang):
            from runtime.executor import Result
            return Result(DONE, action.line(), detail="valor privado")

    monkeypatch.setattr(S.axtree, "capture", lambda reader: snap)
    monkeypatch.setattr(Session, "_write", lambda self, rep: None)
    lines = []
    Session(Brain(), FakeExecutor(), Reader(), log=lambda *a: lines.append(" ".join(map(str, a)))).handle("escribí", "es")
    joined = "\n".join(lines)
    assert "mi clave secreta" not in joined and '"…"' in joined


def test_log_retention_is_bounded(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "200")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "2")
    path = tmp_path / "decisions.jsonl"
    for i in range(30):
        S.append_jsonl(str(path), {"i": i, "pad": "x" * 40})
    files = sorted(tmp_path.iterdir())
    assert path.exists()
    assert len(files) <= 3
    assert not (tmp_path / "decisions.jsonl.3").exists()
    assert all(f.stat().st_size <= 240 for f in files)


# --------------------------------------------------------------------- private serialization
def test_private_serialization_hides_links_buttons_and_user_content():
    snap = Snapshot(
        app={"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 1},
        window="Proyecto secreto – documento",
        texts=["texto visible del usuario"],
        elements=[
            Element(1, "AXLink", "link", "Proyecto secreto", in_web=True),
            Element(2, "AXButton", "button", "Enviar factura 1234"),
            Element(3, "AXRow", "row", "Nota privada", focused=True),
            Element(4, "AXTextField", "textfield", "Buscar", handle="h"),
            Element(5, "AXButton", "button", "botón leído de píxeles", seen=True),
            Element(6, "AXMenuItem", "menu", "Archivo > Guardar", shortcut="cmd+s"),
            Element(7, "AXMenuItem", "menu", "Archivo > Proyecto secreto"),
        ],
    )
    full = snap.serialize()
    for content in ("Proyecto secreto", "Enviar factura 1234", "Nota privada", "texto visible del usuario"):
        assert content in full
    private = snap.serialize(private=True)
    for content in ("Proyecto secreto", "Enviar factura 1234", "Nota privada", "texto visible",
                    "botón leído de píxeles", "documento"):
        assert content not in private
    assert "#1 link" in private and "#2 button" in private and "#3 row focused" in private
    assert '#4 textfield "Buscar"' in private
    assert 'Archivo > Guardar" cmd+s' in private
    assert "Archivo > Proyecto secreto" not in private
    assert "#5 " not in private
    # The local snapshot still has its labels: only the cloud form is stripped.
    assert snap.get(1).label == "Proyecto secreto" and snap.get(2).label == "Enviar factura 1234"
    message = user_message("es", "abrí el proyecto", snap, [], private=True)
    assert "Proyecto secreto" not in message and "Enviar factura 1234" not in message


# --------------------------------------------------------------------- training export
def test_export_scans_every_field_before_writing_anything(monkeypatch, tmp_path):
    out = tmp_path / "public"
    staging = tmp_path / "public.staging"
    writes = []
    real_open = builtins.open

    def spy(file, mode="r", *a, **k):
        if any(flag in mode for flag in "wax+"):
            writes.append(str(file))
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr(builtins, "open", spy)
    rows = [{"messages": [{"role": "user", "content": "no secret here"}, {"content": "hola SECRET"}]}]
    hits, _ = pub.stage_and_publish({"selector.train.jsonl": rows}, "", re.compile("secret"), str(out))
    assert hits == ["secret"]
    assert writes == []                         # nothing on disk before the scan finishes
    assert not out.exists() and not staging.exists()


def test_export_refuses_private_named_fields(monkeypatch, tmp_path):
    out = tmp_path / "public"
    hits, _ = pub.stage_and_publish({"selector.train.jsonl": [{"password": "hunter2"}]}, "",
                                    re.compile("zzz"), str(out))
    assert "password" in hits
    assert not out.exists() and not (tmp_path / "public.staging").exists()


def test_clean_export_publishes_a_fresh_dir(tmp_path):
    out = tmp_path / "public"
    out.mkdir()
    (out / "stale-old.jsonl").write_text('{"old": true}\n', encoding="utf-8")
    hits, _ = pub.stage_and_publish({"selector.train.jsonl": [{"say": "abrí notas"}]}, "",
                                    re.compile("zzz"), str(out))
    assert hits == []
    assert not (out / "stale-old.jsonl").exists()
    assert (out / "selector.train.jsonl").exists() and (out / "AUDIT.txt").exists()
    assert not (tmp_path / "public.staging").exists()


def test_only_approved_public_fixtures_are_kept_and_web_rows_are_dropped():
    snap = Snapshot(app={"name": "Safari", "bundle_id": "com.apple.Safari"},
                    elements=[Element(1, "AXRow", "row", "Proyecto privado", in_web=True),
                              Element(2, "AXLink", "link", "Público", in_web=True)])
    rx = re.compile("zzz")
    assert pub.approved_public({"id": "web-x", "source": {"url": "https://example.com", "html": True}})
    assert pub.approved_public({"id": "x", "source": {"public": True}})
    assert not pub.approved_public({"id": "local", "source": {"app": "Notes"}})
    assert not pub.approved_public({"id": "web-local", "source": {"url": "https://bank.example"}})
    clean = pub.sanitize({"id": "web-x", "source": {"url": "https://example.com", "html": True}}, snap, rx, set())
    assert clean is not None
    assert [e.label for e in clean.elements] == ["Público"]          # the web row is gone too
    assert pub.sanitize({"id": "notes", "source": {"public": True}}, snap, rx, set()) is None
    assert pub.sanitize({"id": "local", "source": {"app": "Notes"}}, snap, rx, set()) is None


# ------------------------------------------------------- the user's own list
def test_an_app_or_site_the_user_added_stays_off_the_cloud(tmp_path, monkeypatch):
    import runtime.preferences as preferences
    import runtime.privacy as privacy
    monkeypatch.setenv("FREEFALL_SETTINGS", str(tmp_path / "settings.json"))
    preferences.load()
    try:
        preferences.add_private("app", "com.tinyspeck.slackmacgap")
        preferences.add_private("site", "example.com")

        assert privacy.is_private(None, "com.tinyspeck.slackmacgap")
        assert privacy.is_private("https://www.example.com/a", "com.apple.Safari")
        assert not privacy.is_private("https://example.org", "com.apple.Safari")
        assert not privacy.is_private(None, "com.apple.Safari")
    finally:
        preferences.reset()


def test_a_value_that_is_not_a_bundle_id_or_a_host_is_refused():
    import runtime.privacy as privacy

    assert privacy.normalize("app", "com.example.app") == "com.example.app"
    assert privacy.normalize("site", "WWW.Example.com") == "www.example.com"
    with pytest.raises(ValueError):
        privacy.normalize("app", "com.example.app/thing")
    with pytest.raises(ValueError):
        privacy.normalize("site", "example")
    with pytest.raises(ValueError):
        privacy.normalize("folder", "example.com")
